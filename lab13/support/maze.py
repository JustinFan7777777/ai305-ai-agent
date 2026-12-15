BOARD = (
    "#########",
    "#..K#..E#",
    "#.#.#D###",
    "#S#...#.#",
    "#...#...#",
    "#########",
)
MOVES = {"north": (-1, 0), "east": (0, 1), "south": (1, 0), "west": (0, -1)}
LIMIT = 20
URL = "http://127.0.0.1:49174"


class Maze:
    def __init__(self):
        self.pos = next((r, row.index("S")) for r, row in enumerate(BOARD) if "S" in row)
        self.visited = {self.pos}
        self.seen = {self.pos, *self.neighbors().values()}
        self.key = self.opened = False
        self.moves = 0
        self.event = "Ready"
        self.result = ""

    def neighbors(self):
        r, c = self.pos
        return {name: (r + dr, c + dc) for name, (dr, dc) in MOVES.items()}

    def tile(self, pos):
        if pos not in self.seen:
            return "?"
        r, c = pos
        tile = BOARD[r][c]
        if tile in "#E" or (tile == "K" and not self.key) or (tile == "D" and not self.opened):
            return tile
        return "+" if pos in self.visited else "."

    def grid(self):
        return ["".join(self.tile((r, c)) for c in range(len(row))) for r, row in enumerate(BOARD)]

    def nearby(self):
        names = {"#": "wall", ".": "new", "+": "visited", "K": "key", "D": "locked door", "E": "exit"}
        return {d: names[self.tile(p)] for d, p in self.neighbors().items()}

    def explored_map(self):
        rows = self.grid()
        r, c = self.pos
        rows[r] = rows[r][:c] + "@" + rows[r][c + 1:]
        return rows

    def observation(self, full=False):
        adjacent = ", ".join(f"{d}: {tile}" for d, tile in self.nearby().items())
        r, c = self.pos
        text = (f"{self.event}. Row {r}, column {c}. Moves {self.moves}/{LIMIT}. "
                f"Key: {self.key}. Door open: {self.opened}.\n{adjacent}.")
        if self.tile(self.pos) == "K" and self.event != "Standing on the key":
            text += " Standing on the key."
        if full:
            text += "\nNorth is up. @ you, # wall, + visited, . new, ? unseen, K key, D door, E exit.\n"
            text += "\n".join(self.explored_map())
        return text

    def act(self, action):
        if self.result:
            return
        adjacent = self.neighbors()
        if action == "look":
            self.event = "Look around"
        elif action == "interact":
            if self.tile(self.pos) == "K":
                self.key = True
                self.event = "Key collected"
            elif any(self.tile(p) == "D" for p in adjacent.values()):
                if self.key:
                    self.opened = True
                    self.event = "Door opened"
                else:
                    self.event = "Key required"
            else:
                self.event = "Nothing to interact with"
        else:
            target = adjacent[action]
            self.moves += 1
            tile = self.tile(target)
            if tile == "#":
                self.event = "Blocked by a wall"
            elif tile == "D":
                self.event = "Door locked"
            else:
                self.pos = target
                self.visited.add(target)
                self.seen.update(self.neighbors().values())
                self.event = f"Moved {action}"
                if tile == "K":
                    self.event = "Standing on the key"
                if tile == "E":
                    self.result = "Escaped"
            if not self.result and self.moves >= LIMIT:
                self.result = "Move limit reached"
            if self.result:
                self.event = self.result
