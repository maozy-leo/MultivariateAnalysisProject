"""Optional local HTML-to-PDF export using an explicitly configured Chromium browser."""

import argparse, os, subprocess
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--analysis", type=Path, required=True)
    p.add_argument("--browser", type=Path, required=True)
    a = p.parse_args()
    folder = a.analysis.resolve()
    html = folder / "report.html"
    pdf = folder / "report.pdf"
    assert html.is_file() and a.browser.is_file()
    flags = [
        str(a.browser.resolve()),
        "--headless",
        "--disable-gpu",
        "--disable-background-networking",
        "--no-first-run",
        "--no-pdf-header-footer",
        "--user-data-dir=" + str(folder / ".pdf-profile"),
        "--print-to-pdf=" + str(pdf),
        html.as_uri(),
    ]
    kw = {}
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        kw["startupinfo"] = si
    result = subprocess.run(flags, capture_output=True, timeout=60, **kw)
    if result.returncode or not pdf.exists() or not pdf.read_bytes().startswith(b"%PDF-"):
        raise RuntimeError(
            "Local browser PDF export failed; HTML remains usable; check browser/sandbox permissions"
        )
    print(pdf)


if __name__ == "__main__":
    main()
