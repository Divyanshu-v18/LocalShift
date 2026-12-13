# Third-party notices

This inventory reflects `/Users/sushant/PROJECTS/localshift/.venv` inspected on 2026-12-13. It is not a release SBOM: no release app was rebuilt or overwritten, and the existing DMG has not been validated as containing this exact environment.

Each component remains under its own licence. Preserve the relevant upstream copyright notices and licence texts when redistributing binaries.

## Runtime components

| Component | Inspected version | Licence / evidence |
|---|---:|---|
| Pillow | 13.0.0 | MIT-CMU; installed wheel contains `PIL/.dylibs` native codecs listed below. |
| pillow-heif | 1.9.0 | Python sources BSD-3-Clause. Its exact upstream binary-wheel manifest labels wheels “GPLv2” and lists libheif, libde265 and x265; see unresolved licence declaration note below. |
| libheif | 1.23.7 | LGPLv3; dynamically linked to libde265 and x265 in inspected arm64 environment. |
| libde265 | 1.1.3 (upstream manifest) | LGPLv3. |
| x265 | 4.3 | GPL version 2 or any later version; GPLv3 route is available. Copyright © MulticoreWare, Inc. |
| pillow-avif-plugin | 1.6.0 | MIT. |
| libavif | 1.4.2 | BSD-2-Clause (Pillow SBOM); bundled by Pillow and pillow-avif-plugin. |
| PyMuPDF / MuPDF | 1.28.2 | AGPLv3 or Artifex commercial licence. LocalShift uses the AGPL option. Preserve upstream `COPYING`. |
| Tesseract | 5.0.0-alpha identifier found in MuPDF binary strings | Apache-2.0; bundled within MuPDF; exact release provenance not verified. |
| Leptonica | Version not established | BSD-2-Clause; symbols found in MuPDF binary; exact bundled source/version not verified. |
| PySide6-Essentials | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only; use the LGPL-3.0-only route and satisfy its relinking/replacement and notice obligations. |
| Shiboken6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only; use LGPL-3.0-only route. |
| PyObjC core and Cocoa, Quartz, UserNotifications, Vision, CoreML bindings | 13.1 | MIT. CoreML is an installed transitive dependency of Vision. |

## Pillow native libraries recorded by its installed SBOM

FreeType 2.14.3 (FTL); FriBiDi 1.0.17 (LGPL-2.1-or-later); HarfBuzz 14.5.0 (MIT); libavif 1.4.2 (BSD-2-Clause); libjpeg/libjpeg-turbo 3.2.0 (IJG and BSD-3-Clause); libtiff 4.7.2; libwebp 1.6.0 (BSD-3-Clause); OpenJPEG 2.5.4 (BSD-2-Clause); Little CMS 2 2.19.1 (MIT); zlib 2.3.3 (Zlib); libxcb 1.17.0 (X11). The SBOM also mentions libimagequant 4.4.1/GPL-3.0-or-later, while Pillow's documentation says its distributed binaries disable libimagequant. Presence in the installed wheel was not established. Additional Brotli and Xau dylibs were present; their precise versions/licence texts need release-level confirmation.

## Build and test tools in the inspected environment

py2app 0.28.10 (MIT or PSF), altgraph 0.17.5 (MIT), macholib 1.16.4 (MIT), modulegraph 0.19.7 (MIT), packaging 26.4 (Apache-2.0 OR BSD-2-Clause), setuptools 84.2.1 (MIT), wheel 0.48.0 (MIT), pytest 9.2.0 (MIT), iniconfig 2.3.1 (MIT), pluggy 1.7.0 (MIT), Pygments 2.21.0 (BSD-2-Clause), pip 25.3 (MIT plus vendored notices).

Build tools are not runtime components unless copied into the app bundle. The bundle must be inspected to determine what was actually distributed.

## pillow-heif wheel-level licence clarification

The upstream 1.9.0 manifest says “GPLv2” for binary wheels, while x265 4.3's source grant permits GPLv2 or any later version and the bundled libheif/libde265 are LGPLv3. This component-level evidence supports a GPLv3-compatible path with AGPLv3, but the wheel-wide wording is not an SPDX expression and is not resolved here. Do not treat this notice as legal confirmation that the wheel as a whole has been cleared for redistribution. See [the versioned manifest](https://github.com/bigcat88/pillow_heif/blob/v1.9.0/LICENSES_bundled.txt), [x265 licence header](https://github.com/Multicorewareinc/x265/blob/4.3/source/x265.h), [x265 COPYING](https://github.com/Multicorewareinc/x265/blob/4.3/COPYING).

## Qt LGPL replacement information

Qt and Shiboken are dynamically linked components in the inspected environment. LGPL-3.0-only permits distribution when its conditions are met, including the required licence notices, corresponding source for the library, and practical ability for recipients to replace/modify the LGPL library in the combined work. The application bundle must not use signing, sealing, or packaging controls to prevent such replacement. A release-specific relinking/replacement procedure and codesign review remain outstanding. See [Qt licensing](https://doc.qt.io/qt-6/licensing.html) and [Qt SBOM documentation](https://doc.qt.io/qt-6/sbom.html).
