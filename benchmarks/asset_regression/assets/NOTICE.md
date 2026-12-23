# Public geometry credits

`box.json` is derived from **Box**, © 2017 Cesium, licensed under
[Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/).
[Original asset and attribution](https://github.com/KhronosGroup/glTF-Sample-Assets/blob/0b4f3a5862f3037c7092206e75c6f2a31a504ca5/Models/Box/README.md).

`avocado.json` is derived from **Avocado**, Microsoft, released under
[CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/).
[Original asset and credit](https://github.com/KhronosGroup/glTF-Sample-Assets/blob/0b4f3a5862f3037c7092206e75c6f2a31a504ca5/Models/Avocado/README.md).

Changes to both assets: extracted triangle positions and indices after applying
glTF scene transforms; omitted textures, materials and normals; merged exactly
coincident positions without a tolerance. Every oriented triangle and its
multiplicity are retained. These files are geometry-only derivatives, not
renderable or attribute-preserving substitutes for the source assets.

The source revision, source GLB SHA-256 and derived JSON SHA-256 are recorded in
`sources.json`. These asset licenses apply to the derived geometry; repository
code and original synthetic fixtures retain the repository's MIT license.
Neither asset author endorses Mesh Repair MCP or the injected-fault tests.
