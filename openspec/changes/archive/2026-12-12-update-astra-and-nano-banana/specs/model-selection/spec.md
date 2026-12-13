# Spec Delta

## Purpose

Defines which models users can select for each purpose and how saved choices remain usable when a model is replaced.

## ADDED Requirements

### Requirement: Astra selection
The system SHALL offer OpenAI `gpt-6.3-astra` in place of `gpt-6.2-astra` for chat, reasoning, copywriting and vision.

#### Scenario: Choosing Astra
- **WHEN** a user lists models for any of the four supported purposes
- **THEN** GPT 6.3 Astra is available and GPT 6.2 Astra is absent
- **AND** selecting Astra routes that purpose to `gpt-6.3-astra`

### Requirement: Preserve saved Astra selections
The system SHALL migrate saved Astra 6.2 choices to Astra 6.3 without changing other choices or historical usage.

#### Scenario: A simulant has mixed selections
- **WHEN** an upgrade encounters `gpt-6.2-astra` for vision and chat and another model for copywriting
- **THEN** vision and chat resolve to `gpt-6.3-astra` and the copywriting choice is unchanged
- **AND** existing usage still identifies the model originally used
