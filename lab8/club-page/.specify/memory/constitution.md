# Campus Club Showcase Constitution

## Core Principles

### I. Plain Web Platform
The page MUST use only semantic HTML, local CSS, and vanilla JavaScript. No framework,
build tool, package, remote font, image service, or API is allowed.

### II. Requirements Traceability
Every interactive behavior MUST be traceable to a requirement in `SPEC.md` and expressed
as an observable acceptance check.

### III. Accessible Interaction
Interactive controls MUST use native buttons, remain keyboard-operable, expose their
selected state, and preserve readable contrast and focus visibility.

### IV. Responsive Simplicity
The layout MUST work at the specified 1200px and 390px viewports without horizontal
scrolling. Prefer a small number of understandable layout rules over unnecessary
abstraction.

### V. Manual Verification
The implementation MUST be checked against the supplied acceptance conditions manually.
No test framework or `tests/` directory should be introduced for this exercise.

## Development Workflow

The implementation follows the sequence: specification, plan, tasks, implementation,
then convergence review. A task is complete only when its acceptance condition can be
observed in the page.

## Governance

This constitution governs the page implementation. The supplied `SPEC.md` is the source
of product requirements; any conflict is resolved in favor of its explicit constraints.

**Version**: 1.0.0 | **Ratified**: 2026-11-10 | **Last Amended**: 2026-11-10
