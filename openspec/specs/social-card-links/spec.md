# Social Card Links

## Purpose

Defines how external links are represented, shortened, previewed, and rendered across main and embedded posts in generated social post cards.

## Requirements

### Requirement: Omit trailing preview-only links from body text under Policy 1
When a main post contains one or two external links that all appear at the trailing end of the post text (followed only by whitespace) and every one of those links produces a rendered link preview card, the system SHALL omit those trailing URLs from the body text and SHALL NOT render a separate references block.

#### Scenario: Single trailing link with preview metadata
- **WHEN** a post text is `"Read this article https://example.com/story"` and that URL produces a link preview card
- **THEN** the card body text SHALL render `"Read this article"`, the link preview card SHALL render below the body, and no references list SHALL render

#### Scenario: Two trailing links that both have preview metadata
- **WHEN** a post ends with two external URLs and both produce link preview cards
- **THEN** both URLs SHALL be omitted from the body text, both preview cards SHALL render, and no references list SHALL render

### Requirement: Render inline contrast-colored markers and single-column references list
Whenever any external link in the main post is not covered by Policy 1—including links without preview metadata, links positioned mid-text, or posts with more than two external links—the system SHALL replace every external URL occurrence in the main body text with a baseline, contrast-colored numbered marker (`[1]`, `[2]`, …) in reading order and SHALL render a single-column references block underneath the post's previews and media (above the platform footer) with each link on its own line.

#### Scenario: Multi-link post without preview metadata
- **WHEN** a post contains a list of 12 external URLs with no preview metadata
- **THEN** the body text SHALL display `[1]` through `[12]` in contrast color at body text baseline in place of each URL, and the references block below the post graphics SHALL list `[1]` through `[12]` one per line

#### Scenario: Duplicate URLs share one reference number
- **WHEN** the same external URL appears twice in the main post body
- **THEN** both occurrences SHALL display the same `[N]` marker and the references block SHALL contain a single entry for that URL

#### Scenario: Literal bracketed numbers without matching references stay plain text
- **WHEN** a post contains literal text like `"[1] First point"` and has no numbered link references
- **THEN** `"[1]"` SHALL render as normal body text without link-marker highlighting

### Requirement: Shorten card reference and preview links via the configured URL shortener
The system SHALL shorten each unique external link rendered in the references block and link preview cards using the configured URL shortener with a 365-day validity window, displaying the shortened URL alongside its destination domain without the `http://` or `https://` scheme prefix. If shortening fails, the card SHALL still render using the scheme-stripped original URL as fallback.

#### Scenario: Reference line displays shortened link and destination domain
- **WHEN** a link to `https://openplzapi.org/de/germany` is shortened to `https://to.appifyhub.com/k8M2p`
- **THEN** its reference line SHALL render `[N]` in contrast color followed by `to.appifyhub.com/k8M2p · openplzapi.org` on a single line

#### Scenario: Link preview card displays shortened URL
- **WHEN** a link preview card is rendered for a link shortened to `https://to.appifyhub.com/k8M2p`
- **THEN** the preview card metadata line SHALL display both the domain and `to.appifyhub.com/k8M2p`

#### Scenario: Shortener failure falls back without failing card rendering
- **WHEN** the URL shortener raises an error while resolving card links
- **THEN** the card SHALL still render, displaying the scheme-stripped original URL truncated to fit the card width, and remaining links in the same render SHALL avoid redundant failing shortener calls

### Requirement: Cap rendered link preview cards at the first two eligible links
The system SHALL render at most two link preview cards per social post card, selecting the first two external links in reading order that carry preview metadata.

#### Scenario: Post with more than two preview-eligible links
- **WHEN** a post contains four external links that all have preview metadata
- **THEN** only the first two SHALL render as link preview cards, while all four SHALL be preserved via `[1]` through `[4]` inline markers and the references block

### Requirement: Preserve readable inline links in embedded posts
When rendering an embedded (quoted or replied-to) post card, the system SHALL NOT strip external URLs from the embedded post text and SHALL NOT assign footnote reference numbers to embedded post links. External URLs in embedded posts SHALL be displayed inline without their `http://` or `https://` scheme prefix.

#### Scenario: Quoted post containing external links renders readable domains
- **WHEN** a social card embeds a quoted post whose text contains `"- Postcodes: http://openplzapi.org"`
- **THEN** the embedded post card SHALL display `"- Postcodes: openplzapi.org"` without dangling colons and without adding entries to the main post's references block
