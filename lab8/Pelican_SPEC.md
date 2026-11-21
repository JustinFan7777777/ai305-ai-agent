# Pelican Riding a Bicycle

## Goal

Create a standalone SVG illustration of a pelican riding a bicycle.

Use this document as the requirements for the Spec Kit workflow. Preserve the visual requirements, implementation constraints, and acceptance conditions when generating the feature specification.

The illustration should be recognizable, visually coherent, and aesthetically pleasing. The exact artistic style is left to the implementer.

## Illustration Content

The illustration must contain one pelican riding one bicycle.

### Pelican

- The bird must be clearly recognizable as a pelican rather than a generic bird.
- Include the characteristic long beak and large throat pouch.
- Show a distinguishable head, neck, body, and wings.
- Include visible legs and feet positioned appropriately for riding.
- The body proportions may be stylized but should remain visually coherent.
- Feather details, facial expression, and additional decorative features are optional.

### Bicycle

- Include two distinct, approximately circular wheels of comparable size.
- Show a recognizable bicycle frame connecting the front and rear assemblies.
- Include a front fork, handlebars, saddle, crank, and pedals.
- Components should connect in a mechanically plausible arrangement.
- The bicycle must appear structurally coherent rather than as disconnected shapes.
- Additional details such as spokes, chain, gears, fenders, or a basket are optional.

### Riding Pose

- The pelican must appear to be riding the bicycle, not merely standing beside it or sitting above it.
- Its body should be positioned naturally above the saddle.
- At least one foot must visibly contact a pedal. Any other visible foot should have a plausible riding position.
- At least one wing should extend toward or interact with the handlebars, suggesting steering.
- The relationship between the pelican and bicycle must be visually clear.
- Minor cartoon exaggerations are acceptable, but disconnected limbs, impossible component arrangements, and ambiguous riding poses should be avoided.

## Composition and Appearance

- Show the complete pelican and bicycle within the illustration.
- Neither wheel, the beak, nor other essential parts may be clipped.
- The pelican and bicycle should remain the primary visual focus.
- Use clear silhouettes and sufficient contrast to distinguish important shapes.
- The scene should remain understandable at both large and small display sizes.
- Choose your own colors, artistic style, proportions, and decorative elements.
- A background, landscape, or other environmental details may be added, but must not obscure the main subjects.
- Animation is not required.

## Implementation Constraints

- Produce a standalone SVG file named `pelican-bicycle.svg`.
- Use native SVG elements such as paths, circles, ellipses, lines, and polygons.
- The artwork must be represented as actual vector graphics, not as an embedded raster image.
- Include an appropriate `viewBox` so the illustration scales without distortion.
- Do not use external images, fonts, CSS files, scripts, or remote resources.
- Do not use an image generation service to produce or embed the artwork.
- Do not require a framework, package installation, build step, or backend.
- The SVG must render by opening `pelican-bicycle.svg` directly in a modern browser.
- The illustration must work offline.
- Use manual browser inspection for this exercise; no automated testing framework is required.
- Spec Kit files may remain alongside the artwork. Preserve this source specification.

## Acceptance Checks

1. Open `pelican-bicycle.svg` directly in a browser. Confirm that it renders successfully without errors or external resources.
2. Verify that the illustration clearly depicts a pelican, including its distinctive long beak and throat pouch.
3. Verify that the bicycle has two wheels, a recognizable frame, handlebars, saddle, and pedaling mechanism.
4. Confirm that the bicycle components are connected in a visually plausible way.
5. Confirm that the pelican is positioned as a rider, with at least one foot on a pedal and a wing interacting with or reaching toward the handlebars.
6. Inspect the overall composition. The pelican and bicycle must be distinguishable, with no important parts overlapping incorrectly or disappearing behind unrelated elements.
7. Display the illustration at widths of 1200 and 390 CSS pixels. Confirm that the complete composition remains visible, without clipping or distortion.
8. Confirm that the SVG contains no embedded raster artwork or external resource dependencies.
9. Assess the overall visual quality, including recognizable anatomy, coherent bicycle geometry, balanced composition, and visual clarity.

## Exercise Deliverables

- Keep the Spec Kit specification, implementation plan, and task list alongside the SVG source.
- Review the generated plan before implementation.
- Produce the final `pelican-bicycle.svg`.
- Render and visually inspect the illustration against the acceptance conditions.
- Show the completed illustration at both large and small display sizes.
- Briefly document one design decision or one visual issue identified and corrected during review. If no correction was necessary, explain one design decision that helped satisfy the specification.
