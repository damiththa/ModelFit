#!/usr/bin/env python3
"""Zero-dependency VS Code Marketplace / Open VSX .vsix Packager & Validator for ModelFit.

Generates a standards-compliant .vsix archive (`modelfit-1.0.0.vsix`) using only
the Python 3.9+ standard library (`zipfile`, `json`, `struct`), verifying all
Visual Studio Marketplace manifest, PNG icon, and bundle requirements.
"""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
from typing import Any, Dict, List, Tuple
from xml.sax.saxutils import escape as xml_escape
import zipfile


ROOT_DIR = Path(__file__).resolve().parent.parent


def verify_png_dimensions(png_path: Path, min_dim: int = 128) -> Tuple[int, int]:
    """Verifies that a file is a valid PNG meeting Marketplace dimension requirements."""
    if not png_path.exists():
        raise FileNotFoundError(f"Missing required PNG asset: {png_path}")
    data = png_path.read_bytes()
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Invalid PNG header in {png_path}")
    width, height = struct.unpack(">II", data[16:24])
    if width < min_dim or height < min_dim:
        raise ValueError(f"PNG {png_path.name} must be >= {min_dim}x{min_dim} (got {width}x{height})")
    return width, height


def build_vsix_manifest(pkg: Dict[str, Any]) -> str:
    """Builds the exact extension.vsixmanifest XML expected by VS Code Marketplace & Open VSX."""
    publisher = xml_escape(str(pkg["publisher"]))
    ext_id = xml_escape(str(pkg["name"]))
    version = xml_escape(str(pkg["version"]))
    display_name = xml_escape(str(pkg.get("displayName", pkg["name"])))
    description = xml_escape(str(pkg.get("description", "")))
    engine = xml_escape(str(pkg.get("engines", {}).get("vscode", "^1.95.0")))

    tags_str = xml_escape(",".join(list(pkg.get("keywords", []))))
    categories_str = xml_escape(",".join(pkg.get("categories", ["AI", "Chat", "Other"])))

    repo_url = xml_escape(str(pkg.get("repository", {}).get("url", "https://github.com/damiththa/ModelFit.git")))
    repo_web = repo_url[:-4] if repo_url.endswith(".git") else repo_url
    bugs_url = xml_escape(str(pkg.get("bugs", {}).get("url", f"{repo_web}/issues")))
    homepage_url = xml_escape(str(pkg.get("homepage", f"{repo_web}#readme")))

    return f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011" xmlns:d="http://schemas.microsoft.com/developer/vsx-schema-design/2011">
\t<Metadata>
\t\t<Identity Language="en-US" Id="{ext_id}" Version="{version}" Publisher="{publisher}" />
\t\t<DisplayName>{display_name}</DisplayName>
\t\t<Description xml:space="preserve">{description}</Description>
\t\t<Tags>{tags_str}</Tags>
\t\t<Categories>{categories_str}</Categories>
\t\t<GalleryFlags>Public</GalleryFlags>
\t\t<Properties>
\t\t\t<Property Id="Microsoft.VisualStudio.Code.Engine" Value="{engine}" />
\t\t\t<Property Id="Microsoft.VisualStudio.Code.ExtensionDependencies" Value="" />
\t\t\t<Property Id="Microsoft.VisualStudio.Code.ExtensionPack" Value="" />
\t\t\t<Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="workspace" />
\t\t\t<Property Id="Microsoft.VisualStudio.Code.LocalizedLanguages" Value="" />
\t\t\t<Property Id="Microsoft.VisualStudio.Services.Links.Source" Value="{repo_url}" />
\t\t\t<Property Id="Microsoft.VisualStudio.Services.Links.Getstarted" Value="{repo_url}" />
\t\t\t<Property Id="Microsoft.VisualStudio.Services.Links.GitHub" Value="{repo_url}" />
\t\t\t<Property Id="Microsoft.VisualStudio.Services.Links.Support" Value="{bugs_url}" />
\t\t\t<Property Id="Microsoft.VisualStudio.Services.Links.Learn" Value="{homepage_url}" />
\t\t\t<Property Id="Microsoft.VisualStudio.Services.GitHubFlavoredMarkdown" Value="true" />
\t\t\t<Property Id="Microsoft.VisualStudio.Services.Content.Pricing" Value="Free" />
\t\t</Properties>
\t\t<License>extension/LICENSE.txt</License>
\t\t<Icon>extension/assets/logo.png</Icon>
\t</Metadata>
\t<Installation>
\t\t<InstallationTarget Id="Microsoft.VisualStudio.Code" />
\t</Installation>
\t<Dependencies />
\t<Assets>
\t\t<Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true" />
\t\t<Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true" />
\t\t<Asset Type="Microsoft.VisualStudio.Services.Content.Changelog" Path="extension/CHANGELOG.md" Addressable="true" />
\t\t<Asset Type="Microsoft.VisualStudio.Services.Content.License" Path="extension/LICENSE.txt" Addressable="true" />
\t\t<Asset Type="Microsoft.VisualStudio.Services.Icons.Default" Path="extension/assets/logo.png" Addressable="true" />
\t</Assets>
</PackageManifest>
"""


def build_content_types_xml() -> str:
    return """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
\t<Default Extension=".json" ContentType="application/json"/>
\t<Default Extension=".js" ContentType="application/javascript"/>
\t<Default Extension=".md" ContentType="text/markdown"/>
\t<Default Extension=".png" ContentType="image/png"/>
\t<Default Extension=".svg" ContentType="image/svg+xml"/>
\t<Default Extension=".txt" ContentType="text/plain"/>
\t<Default Extension=".vsixmanifest" ContentType="text/xml"/>
</Types>
"""


def package_vsix(output_dir: Path = ROOT_DIR) -> Path:
    pkg_path = ROOT_DIR / "package.json"
    if not pkg_path.exists():
        raise FileNotFoundError(f"package.json not found at {pkg_path}")

    pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    for req_field in ("name", "displayName", "version", "publisher", "license", "icon", "main", "engines"):
        if not pkg.get(req_field):
            raise ValueError(f"package.json is missing required Marketplace field: '{req_field}'")

    if len(str(pkg.get("description", ""))) > 200:
        raise ValueError(
            f"VS Code Marketplace enforces description <= 200 chars (got {len(str(pkg['description']))}); "
            "exceeding 200 chars triggers TF400898 upload errors."
        )

    keywords = list(pkg.get("keywords", []))
    if len(keywords) > 5:
        raise ValueError(
            f"VS Code Marketplace / vsce enforces <= 5 keywords (got {len(keywords)})."
        )

    icon_rel = str(pkg["icon"])
    if icon_rel.lower().endswith(".svg"):
        raise ValueError("VS Code Marketplace rejects .svg package icons; icon must be .png")

    width, height = verify_png_dimensions(ROOT_DIR / icon_rel, min_dim=128)
    diag_w, diag_h = verify_png_dimensions(ROOT_DIR / "assets" / "how-it-works-diagram.png", min_dim=200)

    # Ensure README is Marketplace-ready (no raw mermaid blocks or broken relative asset paths)
    readme_text = (ROOT_DIR / "README.md").read_text(encoding="utf-8")
    if "```mermaid" in readme_text:
        raise ValueError("README.md contains a raw ```mermaid block; use a PNG diagram for VS Code Marketplace")
    if 'src="assets/' in readme_text or "](assets/" in readme_text:
        raise ValueError("README.md contains relative assets/ image links; use absolute raw GitHub URLs for Marketplace")

    vsix_filename = f"{pkg['name']}-{pkg['version']}.vsix"
    vsix_path = output_dir / vsix_filename

    files_to_bundle: List[Tuple[Path, str]] = [
        (ROOT_DIR / "package.json", "extension/package.json"),
        (ROOT_DIR / "README.md", "extension/README.md"),
        (ROOT_DIR / "CHANGELOG.md", "extension/CHANGELOG.md"),
        (ROOT_DIR / "LICENSE", "extension/LICENSE.txt"),
        (ROOT_DIR / "models.json", "extension/models.json"),
        (ROOT_DIR / "assets" / "logo.png", "extension/assets/logo.png"),
        (ROOT_DIR / "assets" / "how-it-works-diagram.png", "extension/assets/how-it-works-diagram.png"),
        (ROOT_DIR / "src" / "extension.js", "extension/src/extension.js"),
        (ROOT_DIR / "src" / "modelfitCore.js", "extension/src/modelfitCore.js"),
        (ROOT_DIR / "src" / "hookRunner.js", "extension/src/hookRunner.js"),
    ]

    for src_path, _ in files_to_bundle:
        if not src_path.exists():
            raise FileNotFoundError(f"Required bundle file missing: {src_path}")

    with zipfile.ZipFile(vsix_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", build_content_types_xml())
        zf.writestr("extension.vsixmanifest", build_vsix_manifest(pkg))
        for src_path, arc_name in files_to_bundle:
            zf.write(src_path, arcname=arc_name)

    print("🎯 ModelFit — VS Code Marketplace / Open VSX .vsix Packager")
    print("────────────────────────────────────────────────────────────")
    print(f"✅ Manifest validated: {pkg['publisher']}.{pkg['name']} v{pkg['version']}")
    print(f"✅ PNG Icon verified:  {icon_rel} ({width}x{height} PNG)")
    print(f"✅ Diagram verified:   assets/how-it-works-diagram.png ({diag_w}x{diag_h} PNG)")
    print(f"✅ Bundled files:      {len(files_to_bundle)} extension files (0 runtime npm packages)")
    print(f"✅ Packaged .vsix:     {vsix_path} ({vsix_path.stat().st_size:,} bytes)")
    print("────────────────────────────────────────────────────────────")
    return vsix_path


if __name__ == "__main__":
    try:
        package_vsix()
    except Exception as exc:
        print(f"❌ VSIX Packaging failed: {exc}", file=sys.stderr)
        sys.exit(1)
