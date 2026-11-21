# Campus Club Showcase

## Goal

Build a small static page that helps students browse six fictional campus clubs.
Use this document as the requirements for the Spec Kit workflow. Keep the content
and acceptance conditions below when creating the feature specification.

## Page content

- Page title: `Campus Club Showcase`.
- Introduction: `Find a club for your interests.`
- Four category buttons, in this order: `All`, `Tech`, `Arts`, `Sports`.
- One card per club. Each card shows its name, category, and description.
- A visible count of the clubs currently shown, such as `6 clubs`.

Use exactly these six clubs, in this order:

1. **Robotics Club** — Tech — Build small robots with other students.
2. **Coding Club** — Tech — Learn programming through small projects.
3. **Photography Club** — Arts — Explore campus through your camera.
4. **Music Club** — Arts — Play music and share your favorite songs.
5. **Running Club** — Sports — Join friendly runs around campus.
6. **Badminton Club** — Sports — Practice badminton with new partners.

## Behavior

- Initially, `All` is selected and all six cards are visible.
- Selecting a category shows only its two clubs and updates the count to `2 clubs`.
- Selecting `All` again restores all six cards and the count to `6 clubs`.
- The selected button is visually distinct. Category changes do not reload the page.
- Filtering preserves the order above and does not change any card's content.
- Refreshing the page resets the selection to `All`.

## Layout

- Use a clear heading, category controls, and a card grid.
- At a viewport width of 1200 CSS pixels, show three columns of cards.
- At a viewport width of 390 CSS pixels, show one column with no horizontal scrolling.
- Keep card text readable and controls easy to identify at both widths.
- Use real buttons so filtering also works with the keyboard.
- Choose your own colors, spacing, and fonts. A specific visual style is not required.

## Implementation constraints

- Use plain HTML, CSS, and JavaScript, with `index.html` as the entry page.
- Keep all page assets local. Do not use a framework, package installation, build
  step, external font, image service, or remote API for the page.
- The page must work by opening `index.html` directly in a browser.
- No backend, account system, database, registration form, or deployment is needed.
- Use manual browser checks for this exercise; do not add a test framework or a
  `tests/` directory.
- Spec Kit files may remain alongside the page. Preserve this source specification.

## Acceptance checks

1. Open `index.html`: the title and introduction match this spec, `All` is active,
   the count is `6 clubs`, and all six cards show the required content in order.
2. Select `Tech`: only Robotics Club and Coding Club remain; the count is `2 clubs`.
3. Select `Arts`, then `Sports`: each selection shows only the corresponding pair,
   updates the active button, and keeps the count at `2 clubs`.
4. Select `All`: all six cards return. Refresh: `All` remains the initial selection.
5. Use Tab and Enter or Space to operate the category buttons.
6. Inspect the page at widths of 1200 and 390 CSS pixels: the grid has three and one
   columns respectively, with no clipped text or horizontal scrolling.
7. Confirm that the page works without remote resources and without a build step.

## Exercise deliverables

Keep the Spec Kit specification, plan, and task list together with the page source.
Review the plan before implementation, then check the page against the acceptance
conditions above. Show the desktop page, a filtered view, and the narrow layout.
Briefly explain one decision you reviewed or one mismatch you corrected; a failure
is not required if the first implementation satisfies the spec.
