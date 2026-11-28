# Sourced outline catalogue

These shapes are adapted artwork and geographic data, not geometry generated
by the language model. The catalogue currently contains 5,612 entries. Each
entry retains its original author, exact source URL, source SHA-256, license,
and applied adaptations. Exported figures must retain that source credit.

## Game-icons.net

Icons made by the authors named individually in `outlines.json` (including
Delapouite, Lorc, and other contributors). Available at https://game-icons.net.
Licensed under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
Pinned source revision: `82d948812bfe3f269ef8f731dcdb07b08160edc4`.

Adaptations: white foreground paths are flattened; interior detail is removed;
small decorative gaps are closed with a 9-pixel radius on the original
512-pixel canvas; the largest connected component must retain at least 95%
of foreground area. Outlines are simplified and normalized. Assets with major
disconnected parts are excluded. This can still lose distinguishing details;
it does not certify recognizability.

## Twemoji

Graphics by Twitter, Inc. and other Twemoji contributors, maintained at
https://github.com/jdecked/twemoji. Licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Pinned revision: `b6b55fef1e8636b540a6d016a4729ca8cdf2e60b` (v17.0.3).
The original graphics license is in `sources/TWEMOJI-LICENSE-GRAPHICS`.

Adaptations: render source SVG at 288 pixels for boundary extraction; remove
interior detail; close gaps using a 9-by-9 pixel kernel; retain the largest
component only when it covers at least 95% of foreground area; simplify and
normalize. Flag emoji are excluded because their rectangular silhouettes do
not represent country outlines. Increasing N samples the extracted shape more
closely; it cannot restore details absent from this source contour.

Names come from Unicode Emoji 17.0, with source hash in `sources.lock.json`.
Unicode data terms: https://www.unicode.org/license.txt.

## Natural Earth

Country boundaries from [Natural Earth](https://www.naturalearthdata.com/),
public domain, release 5.1.1 at revision
`ca96624a56bd078437bca8184e78163e5039ad19`.
The Ukraine point-of-view file includes Crimea in Ukraine. These are geographic
land outlines, not front lines or current-control boundaries.

Adaptations: largest connected landmass only; omit islands and holes; project
locally using equirectangular coordinates; simplify and normalize uniformly
around the bounding-box center. This intentionally cannot show all components
of archipelagos under the single-outline contract.

Runtime: downloaded catalogue is read locally. No retrieval network requests
or paid services are used. Rebuild with the scripts documented in the README.
