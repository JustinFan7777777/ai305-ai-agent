import argparse
import json
import os
import re
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

from openai import AsyncOpenAI


DATA = Path(__file__).resolve().parent / "data"
SOURCES = json.loads((DATA / "sources.json").read_text(encoding="utf-8"))
QUESTION = (
    "Can our lab shorten its software project schedule by adopting AI coding assistants? "
    "Compare evidence on task time and workplace output, and propose a local pilot."
)
TIME_BRIEF = "Compare measured completion time on a new task and on familiar repositories."
NOTE_FORMAT = (
    'Return exactly one JSON object and nothing else: {"findings": [{"claim": "...", '
    '"source_id": "...", "quote": "..."}], "gap": "..."}. No markdown fences and no '
    'explanation before or after the JSON. Use at most two findings. Copy one short '
    'passage exactly from a note you opened. If evidence is missing, return an empty '
    'findings list and explain the gap.'
)
READER_BRIEFS = (
    "Read PENG and METR. Compare the new-task timing with the familiar-repository timing. "
    "Return up to two findings and a gap about applying them to our team.",
    "Read CUI. Report the weekly-output estimate and explain what that measure does not tell us.",
    "Read FOLLOWUP. Report the participant/task selection problem and what local pilot design it suggests.",
)
LEAD_PROMPT = (
    "You lead a fixed three-reader review. The only available source IDs are PENG, METR, "
    "CUI and FOLLOWUP. Do not ask readers to search outside this library. Use exactly "
    "these three briefs, one per reader, verbatim:\n" + "\n".join(READER_BRIEFS) + "\n"
    "Call spawn_subagent three times. Then call get_subagent_result(wait=True) for each "
    "returned agent_id. Do not spawn a fourth reader or a verification reader. After all three results are available, write the final JSON immediately. Read the findings and gaps before "
    "writing. Return JSON with claims, uncertainty and pilot. Keep the study setting and "
    "measurement unit attached to every claim."
)


def tool(name, description, parameter):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": {parameter: {"type": "string"}},
                       "required": [parameter], "additionalProperties": False},
    }}


READ_SOURCE = {
    "type": "function",
    "function": {
        "name": "read_source",
        "description": "Open a course reading note and its primary-source link by ID.",
        "parameters": {
            "type": "object",
            "properties": {"source_id": {"type": "string", "enum": list(SOURCES)}},
            "required": ["source_id"],
            "additionalProperties": False,
        },
    },
}
READER_TOOLS = [
    tool("search_sources", "Search source titles and keywords. Returns IDs and titles.", "query"),
    READ_SOURCE,
]
SUBAGENT_TOOLS = [READ_SOURCE]
SPAWN_SUBAGENT = tool(
    "spawn_subagent",
    "Start a background reader with one research brief. Returns its agent ID.",
    "brief",
)
GET_RESULT = {
    "type": "function",
    "function": {
        "name": "get_subagent_result",
        "description": "Check one background reader, or wait for its result.",
        "parameters": {
            "type": "object",
            "properties": {
                "agent_id": {"type": "string"},
                "wait": {"type": "boolean"},
            },
            "required": ["agent_id", "wait"],
            "additionalProperties": False,
        },
    },
}


def search_sources(query):
    terms = set(re.findall(r"[a-z0-9]+", query.lower()))
    matches = []
    for source_id, source in SOURCES.items():
        words = set(re.findall(r"[a-z0-9]+", (source["title"] + " " + source["keywords"]).lower()))
        score = len(terms & words)
        if score:
            matches.append((score, source_id))
    matches.sort(key=lambda item: (-item[0], item[1]))
    return [{"source_id": key, "title": SOURCES[key]["title"]} for _, key in matches]


def library_dispatch(opened):
    async def handle(call_id, name, args):
        if name == "search_sources":
            return search_sources(args["query"])
        source_id = args["source_id"]
        source = SOURCES[source_id]
        opened[source_id] = source["note"]
        return {"source_id": source_id, "url": source["url"], "note": source["note"]}
    return handle


class Session:
    def __init__(self, client, trace_path):
        self.client = client
        self.trace_path = trace_path
        self.run_dir = trace_path.parent
        self.model = os.getenv("DASHSCOPE_MODEL", "qwen3.8-flash")
    def event(self, agent_id, event, **fields):
        row = {"agent_id": agent_id, "event": event, **fields}
        with self.trace_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    async def reply(self, agent_id, messages, tools):
        result_ids = [m["tool_call_id"] for m in messages if m["role"] == "tool"]
        self.event(agent_id, "model_request", message_count=len(messages), result_ids=result_ids)
        reply = await self.client.chat.completions.create(
            model=self.model, messages=messages, tools=tools,
            max_tokens=2000, extra_body={"enable_thinking": False},
        )
        choice = reply.choices[0]
        if choice.finish_reason not in {"stop", "tool_calls"}:
            raise RuntimeError(f"Incomplete model reply: {choice.finish_reason}")
        return choice.message.model_dump(include={"role", "content", "tool_calls"}, exclude_none=True)

    async def invoke(self, agent_id, call, tools, dispatch):
        call_id = call["id"]
        name = call["function"]["name"]
        arguments = call["function"]["arguments"]
        self.event(agent_id, "tool_call", call_id=call_id, tool=name, arguments=arguments)
        print(agent_id, "->", name, f"({call_id})")
        try:
            args = json.loads(arguments)
            if not isinstance(args, dict):
                raise ValueError("Tool arguments must be an object.")
            schema = next((t["function"] for t in tools if t["function"]["name"] == name), None)
            if schema is None:
                raise ValueError("This tool is unavailable to this agent.")
            properties = schema["parameters"]["properties"]
            if set(args) != set(properties):
                raise ValueError(f"Expected fields: {sorted(properties)}.")
            for key, value in args.items():
                if properties[key]["type"] == "string" and (not isinstance(value, str) or not value.strip()):
                    raise ValueError(f"{key} must be a nonempty string.")
                if properties[key]["type"] == "boolean" and not isinstance(value, bool):
                    raise ValueError(f"{key} must be true or false.")
            result = await dispatch(call_id, name, args)
        except (KeyError, ValueError) as exc:
            result = {"error": str(exc)}
        self.event(agent_id, "tool_result", call_id=call_id, tool=name, result=result)
        return result


@asynccontextmanager
async def connect():
    trace = Path(tempfile.mkdtemp(prefix="lab10-")) / "trace.jsonl"
    key = os.getenv("DASHSCOPE_API_KEY")
    if not key:
        raise SystemExit("Set DASHSCOPE_API_KEY.")
    print("TRACE:", trace)
    async with AsyncOpenAI(api_key=key, max_retries=0, timeout=60.0,
                           base_url=os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")) as client:
        yield Session(client, trace)


def reader_arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--turns", type=int, choices=range(1, 7), default=6,
                        help="Maximum model turns for the reader (default: 6).")
    return parser.parse_args()


def research_arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--question", default=QUESTION)
    return parser.parse_args()


def checked_note(note, opened):
    """Validate one subagent note against the sources that subagent opened."""
    if not isinstance(note, dict):
        raise ValueError("Expected a research note object.")
    findings = note.get("findings")
    gap = note.get("gap")
    if not isinstance(findings, list) or len(findings) > 3 or not isinstance(gap, str) or not gap.strip():
        raise ValueError("Expected up to three findings and a statement of the remaining gap.")
    checked = []
    for item in findings:
        if not isinstance(item, dict):
            raise ValueError("Expected a finding object.")
        source_id, claim, quote = (item.get(key) for key in ("source_id", "claim", "quote"))
        if not all(isinstance(value, str) and value.strip() for value in (source_id, claim, quote)):
            raise ValueError("Every finding needs a source ID, claim and supporting passage.")
        if source_id not in opened:
            raise ValueError(f"{source_id} was never opened by this reader.")
        if quote not in opened[source_id]:
            raise ValueError(f"The quoted passage is missing from {source_id}.")
        checked.append({"source_id": source_id, "claim": claim, "quote": quote})
    return {"findings": checked, "gap": gap}


def parse_json_response(text):
    """Extract a JSON object from a model response, including fenced JSON."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.lstrip().startswith("json"):
            text = text.lstrip()[4:].lstrip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The final response did not contain a JSON object.")
    return json.loads(text[start:end + 1])


def check_claim_sources(claims, children):
    """Require every claim to cite evidence returned by a completed subagent."""
    available = {item["source_id"] for child in children if child["status"] == "completed"
                 for item in child["findings"]}
    for claim in claims:
        if not isinstance(claim, dict) or not isinstance(claim.get("text"), str) or not claim["text"].strip():
            raise ValueError("Expected claim text.")
        refs = claim.get("sources")
        if not isinstance(refs, list) or not refs or not all(isinstance(ref, str) and ref in available for ref in refs):
            raise ValueError(f"Claim cites missing evidence: {refs}")
    return available


def normalize_report(raw):
    """Normalize common model variations into the report shape used by the course."""
    if not isinstance(raw, dict):
        raise ValueError("Expected a report object.")
    claims = []
    for item in raw.get("claims", []):
        if not isinstance(item, dict):
            continue
        text = item.get("text") or item.get("claim")
        sources = item.get("sources")
        if not sources and item.get("source_id"):
            sources = [item["source_id"]]
        claims.append({"text": text, "sources": sources})
    uncertainty = raw.get("uncertainty")
    if isinstance(uncertainty, list):
        uncertainty = " ".join(str(item) for item in uncertainty)
    pilot = raw.get("pilot")
    if isinstance(pilot, dict):
        parts = [str(pilot.get("goal", ""))]
        parts.extend(str(item) for item in pilot.get("design", []))
        pilot = " ".join(part for part in parts if part)
    return {"claims": claims, "uncertainty": uncertainty, "pilot": pilot}


def format_report(report, children):
    """Validate a report and render the human-readable Markdown body."""
    if not isinstance(report, dict) or not isinstance(report.get("claims"), list):
        raise ValueError("Expected a list of claims.")
    if not all(isinstance(report.get(key), str) and report[key].strip() for key in ("uncertainty", "pilot")):
        raise ValueError("The report must explain the uncertainty and propose a pilot.")
    claims = report["claims"]
    available = check_claim_sources(claims, children)
    lines = []
    for claim in claims:
        lines.append(claim["text"] + " " + " ".join(f"[{ref}]" for ref in claim["sources"]))
    lines.extend(["", "UNCERTAINTY: " + report["uncertainty"], "PROPOSED PILOT: " + report["pilot"], "", "WORKERS:"])
    for child in children:
        lines.append(f"{child['agent_id']} | {child['status']} | {child['gap']}")
    lines.extend(["", "RETURNED SOURCES:"])
    for ref in sorted(available):
        lines.append(f"{ref} {SOURCES[ref]['url']}")
    return "\n".join(lines) + "\n"


def visible_text(reply):
    """Return the text field when the model returned a JSON wrapper."""
    try:
        value = json.loads(reply)
    except (TypeError, json.JSONDecodeError):
        return reply
    if isinstance(value, dict):
        return value.get("summary") or value.get("content") or reply
    return reply


def compact(text, limit):
    """Trim a subagent summary to a fixed character budget."""
    text = visible_text(text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "..."


async def local_reader_checks():
    """Run the offline search/open and evidence-validation examples."""
    opened = {}
    read = library_dispatch(opened)
    checks = []
    checks.append("SEARCH: " + json.dumps(await read("s1", "search_sources", {"query": "completion time"}), ensure_ascii=False))
    checks.append("OPEN: " + json.dumps(await read("r2", "read_source", {"source_id": "METR"}), ensure_ascii=False))
    finding = {"source_id": "METR", "claim": "The maintainers took longer.",
               "quote": "With early-2025 AI available, these maintainers took 19% longer per issue."}
    for label, candidate in [
        ("Read passage", finding),
        ("Catalog only", {"source_id": "PENG", "claim": "The server task took less time.",
                          "quote": "The reported 55.8% reduction is conditional on completing this particular assignment."}),
        ("Changed passage", dict(finding, quote=finding["quote"].replace("19%", "91%"))),
    ]:
        try:
            result = checked_note({"findings": [candidate], "gap": "Local timing is unknown."}, opened)
            checks.append(f"{label}: {json.dumps(result, ensure_ascii=False)}")
        except ValueError as error:
            checks.append(f"{label}: rejected: {error}")
    return checks
