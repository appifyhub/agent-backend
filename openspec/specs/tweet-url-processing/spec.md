# Tweet URL Processing

## Purpose

Defines how Twitter/X URL entities are classified, preserved, and expanded when fetching structured and plain-text tweet content.

## Requirements

### Requirement: Classify Twitter/X domains by parsed hostname
The system SHALL classify a URL as a Twitter/X domain only when its parsed hostname is `x.com`, `twitter.com`, or a subdomain of either, rather than matching substrings anywhere in the URL.

#### Scenario: Unrelated domain ending in x.com is treated as external
- **WHEN** a tweet contains a URL expanding to `https://dropbox.com/file` or `https://matrix.com/docs`
- **THEN** the URL SHALL be classified as an external link rather than a Twitter/X link

#### Scenario: X and Twitter subdomains are recognized
- **WHEN** a tweet contains a URL expanding to `https://mobile.twitter.com/user/status/987654321` or `https://x.com/user/status/987654321`
- **THEN** the URL SHALL be classified as a Twitter/X link

### Requirement: Strip only self-media and rendered quoted-tweet URLs during structured parsing
When parsing a tweet into structured data, the system SHALL remove `t.co` URLs only when they reference the tweet's own media or the single quoted tweet selected for embedding. All other `t.co` URLs—including external links without Open Graph metadata and non-quoted X/Twitter links—SHALL be replaced inline with their expanded URL instead of being deleted.

#### Scenario: External links without preview metadata remain in structured text
- **WHEN** a tweet (including a long-form note tweet) contains external `t.co` links whose entities omit `title` and `description`
- **THEN** each `t.co` URL SHALL be replaced in the structured text with its unwound or expanded URL, preserving surrounding text and punctuation

#### Scenario: Self-referencing media URL is removed
- **WHEN** a tweet contains a `t.co` URL expanding to `/status/{tweet_id}/photo/1` on a Twitter/X host matching the tweet's own ID
- **THEN** that `t.co` URL SHALL be removed from the structured text without producing a link preview or quoted tweet reference

#### Scenario: Quoted tweet URL is removed while additional X links are preserved
- **WHEN** a tweet references one quoted tweet URL and also contains a link to an X profile or a second tweet URL
- **THEN** the quoted tweet URL SHALL be removed and recorded as the quoted tweet ID, while the additional X link SHALL remain in the structured text as its expanded URL

### Requirement: Preserve full non-www hostnames for extracted link domains
When deriving a display domain from an expanded URL, the system SHALL strip only a leading `www.` prefix and SHALL preserve meaningful subdomains.

#### Scenario: Subdomain hostnames remain intact
- **WHEN** a link expands to `https://tagesschau.api.bund.dev/feed` or `https://www.openplzapi.org/de`
- **THEN** the derived domains SHALL be `tagesschau.api.bund.dev` and `openplzapi.org` respectively

### Requirement: Expand t.co URLs in plain-text tweet output
When formatting a tweet as plain text, the system SHALL remove self-referencing media `t.co` URLs and replace all remaining `t.co` URLs with their unwound or expanded URLs.

#### Scenario: Plain-text output exposes real destinations
- **WHEN** plain-text tweet content is resolved for a tweet containing `Check https://t.co/abc` expanding to `https://openplzapi.org` and a self-media `t.co` URL
- **THEN** the plain-text output SHALL contain `https://openplzapi.org` and SHALL omit the self-media `t.co` URL
