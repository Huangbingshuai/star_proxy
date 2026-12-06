# Model brand assets

The SVGs in this folder are bundled locally from the repository's existing `public/model-icons` collection. That collection copies these assets from `@lobehub/icons-static-svg@1.94.0`, an MIT-licensed project by LobeHub. The MIT license is included in [LICENSE.txt](./LICENSE.txt).

Upstream project: <https://github.com/lobehub/lobe-icons>
Pinned icon package: <https://www.npmjs.com/package/@lobehub/icons-static-svg/v/1.94.0>

The icon collection license does not transfer ownership of vendor names, logos, or other trademarks. Those marks remain with their respective owners. The images are displayed only to identify the manufacturer attached to a model in the current catalog. Their use does not imply sponsorship, partnership, or endorsement. Do not recolor, distort, or use these assets as this product's identity.

This set uses LobeHub's local assets where a suitable first-party icon asset with verifiable reuse terms was not available. Vite imports each used SVG through `?url` and emits it with the application build; pages do not request these icons from a remote CDN. Unknown manufacturer values receive no brand asset and keep the modality icon.
