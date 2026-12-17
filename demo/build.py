"""Build the online demo: the same app, running in the visitor's browser (stlite = Streamlit on WebAssembly).

    python demo/build.py            → writes _site/ (index.html + app.zip), ready for GitHub Pages

GitHub Actions runs this on every push (.github/workflows/pages.yml), so the demo always matches the code.
To preview it locally: `python -m http.server -d _site 8000`, then open http://localhost:8000
"""
from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"
STLITE = "1.14.0"         # @stlite/browser version (it bundles Streamlit 1.65)

INCLUDE = ["app.py", "ui.py", "views", "copilot", "config/default.yaml"]
REQUIREMENTS = ["pandas", "altair", "pyyaml", "requests", "openpyxl"]

PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Job Hunt Copilot · live demo</title>
  <link rel="icon" href="data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 100 100%22><text y=%22.9em%22 font-size=%2290%22>🧭</text></svg>">
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@stlite/browser@__STLITE__/build/stlite.css" />
  <style>
    #loading {font-family: "Source Sans Pro", system-ui, sans-serif; color: #1d2433; max-width: 520px;
              margin: 18vh auto 0; text-align: center; line-height: 1.5}
    #loading h1 {font-size: 1.6rem; margin-bottom: .3rem}
    #loading p {color: #6b7280}
    .bar {height: 4px; background: #e5e7eb; border-radius: 2px; overflow: hidden; margin: 1.4rem auto; width: 240px}
    .bar div {height: 100%; width: 40%; background: #2f6fdf; animation: slide 1.2s ease-in-out infinite}
    @keyframes slide {0% {margin-left: -40%} 100% {margin-left: 100%}}
  </style>
</head>
<body>
  <div id="root">
    <div id="loading">
      <h1>🧭 Job Hunt Copilot</h1>
      <div class="bar"><div></div></div>
      <p>Starting the live demo in your browser…<br>The first visit takes 15–30 seconds (it downloads Python).
         Nothing is sent anywhere: it all runs on your computer.</p>
      <p><a href="__REPO__">Source code on GitHub</a></p>
    </div>
  </div>
  <script type="module">
    import { mount } from "https://cdn.jsdelivr.net/npm/@stlite/browser@__STLITE__/build/stlite.js";
    const base = new URL(".", document.baseURI).href;
    mount({
      entrypoint: "app.py",
      requirements: __REQS__,
      prebuiltPackageNames: ["sqlite3"],
      archives: [{ url: base + "app.zip", format: "zip" }],
      env: { COPILOT_DEMO: "1" },
      streamlitConfig: {
        "client.toolbarMode": "minimal",
        "theme.base": "light",
        "theme.primaryColor": "#2f6fdf",
        "theme.backgroundColor": "#ffffff",
        "theme.secondaryBackgroundColor": "#f5f7fa",
        "theme.textColor": "#1d2433",
      },
    }, document.getElementById("root"));
  </script>
</body>
</html>
"""


def build() -> Path:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    with zipfile.ZipFile(OUT / "app.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for item in INCLUDE:
            path = ROOT / item
            files = [path] if path.is_file() else sorted(p for p in path.rglob("*.py*") if "__pycache__" not in p.parts)
            for f in files:
                z.write(f, f.relative_to(ROOT).as_posix())
    html = (PAGE.replace("__STLITE__", STLITE).replace("__REQS__", str(REQUIREMENTS).replace("'", '"'))
            .replace("__REPO__", "https://github.com/Nassaux/job-hunt-copilot"))
    (OUT / "index.html").write_text(html, encoding="utf-8")
    (OUT / "404.html").write_text(html, encoding="utf-8")    # opening /jobs etc. directly still loads the app
    (OUT / ".nojekyll").write_text("")
    return OUT


if __name__ == "__main__":
    out = build()
    print(f"Built {out}: " + ", ".join(sorted(p.name for p in out.iterdir())))
