# Spec Delta

## ADDED Requirements

### Requirement: Nano Banana 3 image requests
The system SHALL offer `google/nano-banana-3` on Replicate alongside the existing image choices without changing presets. Requests SHALL include only `prompt`, `aspect_ratio`, `resolution`, `output_format` and, for edits, `image_input`.

#### Scenario: Prompt without references
- **WHEN** a caller selects Nano Banana 3 with a prompt and no references or size overrides
- **THEN** Replicate receives the prompt, `2:3`, `2K` and `png` without `image_input`, search flags or safety overrides
- **AND** the caller receives the completed prediction's image URL

#### Scenario: Editing with references
- **WHEN** a caller supplies reference URLs and no aspect ratio
- **THEN** Replicate receives the URLs in order as `image_input` and `aspect_ratio` is `match_input_image`

#### Scenario: Explicit settings
- **WHEN** a caller requests a square 1K image with or without a reference
- **THEN** Replicate receives `aspect_ratio` of `1:1` and `resolution` of `1K`

### Requirement: Nano Banana 3 resolution pricing
The system SHALL use the same output resolution for the balance check, the prediction and the successful generation charge.

#### Scenario: Output cost by size
- **WHEN** a caller generates a Nano Banana 3 image at 1K, 2K or 4K
- **THEN** the estimated and billed output cost uses the corresponding Nano Banana 3 rate, without an extra fee for references
