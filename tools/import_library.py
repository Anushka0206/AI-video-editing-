"""Fill scene_kit/library with the full Tabler outline icons (MIT) and Google's Noto Animated Emoji (CC BY 4.0).
Run again to repair or update: python tools/import_library.py. Downloads only; nothing is sent."""
import io
import json
import re
import tarfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "scene_kit" / "library"
TABLER = "3.31.0"
TABLER_URL = f"https://registry.npmjs.org/@tabler/icons/-/icons-{TABLER}.tgz"
NOTO_INDEX = "https://googlefonts.github.io/noto-emoji-animation/data/api.json"
NOTO_FILE = "https://fonts.gstatic.com/s/e/notoemoji/latest/{}/lottie.json"


def get(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def tabler():
    """Read straight out of the archive, so nothing from it is ever written under its own file names."""
    with tarfile.open(fileobj=io.BytesIO(get(TABLER_URL)), mode="r:gz") as tar:
        read = lambda name: tar.extractfile("package/" + name).read().decode("utf-8")
        tags, licence = json.loads(read("icons.json")), read("LICENSE")
        out, skipped = {}, []
        for member in tar.getnames():
            found = re.fullmatch(r"package/icons/outline/([a-z0-9-]+)\.svg", member)
            if not found:
                continue
            name, svg = found[1], tar.extractfile(member).read().decode("utf-8")
            shapes = set(re.findall(r"<([a-z]+)", svg)) - {"svg"}
            paths = [d for d in re.findall(r'<path[^>]*? d="([^"]+)"', svg) if not d.startswith("M0 0h24v24")]
            if shapes != {"path"} or not paths:
                skipped.append(name)  # the renderer draws paths only
                continue
            out[name] = dict(tags=[str(t).lower() for t in tags.get(name, {}).get("tags", [])], paths=paths)
    (LIB / "tabler.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    (LIB / "LICENSE-Tabler.txt").write_text(licence, encoding="utf-8")
    return len(out), skipped


def noto():
    (LIB / "noto").mkdir(parents=True, exist_ok=True)
    icons = json.loads(get(NOTO_INDEX))["icons"]

    def one(icon):
        code = icon["codepoint"]
        if not re.fullmatch(r"[0-9a-f_]+", code) or re.search(r"_1f3f[b-f]", code):  # skin-tone copies of the same picture
            return None
        path = LIB / "noto" / f"{code}.json"
        try:
            if not path.exists():
                data = json.loads(get(NOTO_FILE.format(code)))
                if data.get("assets") and any("p" in a for a in data["assets"]):
                    return None  # would load an image from somewhere else
                path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        except (OSError, ValueError):
            return None
        names = [t.strip(":").replace("-", " ").lower() for t in icon.get("tags", [])]
        return code, dict(names=names, category=(icon.get("categories") or [""])[0], popularity=icon.get("popularity", 0))

    with ThreadPoolExecutor(12) as pool:
        out = dict(filter(None, pool.map(one, icons)))
    (LIB / "noto.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (LIB / "LICENSE-Noto.txt").write_text(
        "Noto Animated Emoji by Google, licensed CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).\n"
        "Source: https://googlefonts.github.io/noto-emoji-animation/\nCredit is required when you publish a video that shows them.\n", encoding="utf-8")
    return len(out), len(icons)


if __name__ == "__main__":
    LIB.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(2) as both:
        a, b = both.submit(tabler), both.submit(noto)
        count, skipped = a.result()
        print(f"tabler: {count} icons, {len(skipped)} skipped (not only paths): {skipped[:8]}")
        print("noto: {} of {} animations".format(*b.result()))
