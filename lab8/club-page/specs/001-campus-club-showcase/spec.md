# Feature Specification: Campus Club Showcase

## Overview

Create a small static page that lets students browse six fictional campus clubs by
category. The page must work by opening `index.html` directly, without a build step or
network access.

## User Stories & Acceptance Scenarios

### User Story 1 - Browse all clubs (Priority: P1)

As a student, I want to see the available clubs immediately so that I can scan their
names, categories, and descriptions.

**Acceptance scenarios**

1. Given the page is opened, when no interaction has occurred, then the title is
   `Campus Club Showcase`, the introduction is `Find a club for your interests.`, `All`
   is selected, the count is `6 clubs`, and all six clubs appear in the specified order.
2. Given the page is refreshed, then the selection resets to `All` and all six clubs are
   visible.

### User Story 2 - Filter clubs by category (Priority: P1)

As a student, I want to choose a category so that irrelevant clubs are hidden.

**Acceptance scenarios**

1. Given all clubs are visible, when `Tech` is selected, then only Robotics Club and
   Coding Club remain and the count reads `2 clubs`.
2. Given a category is selected, when `Arts` or `Sports` is selected, then only the
   corresponding two clubs remain, the selected control changes, and the count remains
   `2 clubs`.
3. Given a category is selected, when `All` is selected, then all six clubs return in
   their original order and the count reads `6 clubs`.
4. Category changes do not reload the page and do not change card content.

### User Story 3 - Use the page responsively and accessibly (Priority: P1)

As a student on different devices, I want readable cards and keyboard-operable controls.

**Acceptance scenarios**

1. At 1200 CSS pixels the cards display in three columns.
2. At 390 CSS pixels the cards display in one column with no horizontal scrolling.
3. Tab reaches each category button, and Enter or Space activates the focused button.
4. The selected button is visually distinct and exposes its selected state.

## Functional Requirements

- **FR-001:** The page MUST contain the exact title, introduction, four buttons in the
  order All, Tech, Arts, Sports, and six specified club records.
- **FR-002:** Each card MUST show the club name, category, and description.
- **FR-003:** The initial and refreshed state MUST show all six clubs with All selected.
- **FR-004:** Selecting a category MUST filter to its two clubs, update the count, and
  preserve the specified ordering.
- **FR-005:** Selecting All MUST restore all six cards without a page reload.
- **FR-006:** Controls MUST be native buttons with keyboard support and a visible selected
  state.
- **FR-007:** The page MUST use only local plain HTML, CSS, and JavaScript.
- **FR-008:** The layout MUST use three columns at 1200px and one column at 390px without
  horizontal scrolling.

## Success Criteria

- **SC-001:** All acceptance scenarios for User Stories 1-3 pass by manual inspection.
- **SC-002:** `index.html` opens directly and loads the page without remote resources.
- **SC-003:** The page has no horizontal overflow at the required narrow viewport.

## Assumptions

- The count is rendered as `{number} clubs`.
- Refresh state is achieved by keeping the selected category in memory only; no storage
  is needed.
