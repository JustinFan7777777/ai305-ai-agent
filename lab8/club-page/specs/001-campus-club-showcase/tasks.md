# Tasks: Campus Club Showcase

## Dependencies

`T001` -> `T002` -> `T003`; `T003` enables `T004` and `T005`; `T004` and `T005` enable
`T006`.

## Phase 1: Setup

- [x] T001 [P1] [US1] Create the local page file structure with `index.html`, `styles.css`,
  and `script.js`.

## Phase 2: Foundational implementation

- [x] T002 [P1] Define the six ordered club records and filter state in `script.js`.
- [x] T003 [P1] Add semantic page structure, category buttons, count region, and card
  container in `index.html`.

## Phase 3: User Story 1 - Browse all clubs

**Independent test:** Open `index.html` and verify the exact title, introduction, six
cards, order, and `6 clubs` count.

- [x] T004 [P1] [US1] Render all clubs and their name, category, and description from
  `script.js`.

## Phase 4: User Story 2 - Filter by category

**Independent test:** Activate Tech, Arts, Sports, and All and verify each pair, count,
order, selected state, and no page reload.

- [x] T005 [P1] [US2] Implement button filtering, count updates, and `aria-pressed`
  synchronization in `script.js`.

## Phase 5: User Story 3 - Responsive and accessible UI

**Independent test:** Check keyboard activation and inspect the grid at 1200px and 390px.

- [x] T006 [P1] [US3] Add card grid responsiveness, focus styles, selected styles, and
  overflow-safe spacing in `styles.css`.

## Phase 6: Polish and verification

- [x] T007 [P1] Verify all acceptance scenarios manually and record the procedure in
  `quickstart.md`.

## Implementation Strategy

Deliver the smallest complete version first: static structure and data, then rendering
and filtering, then responsive styling and manual verification.
