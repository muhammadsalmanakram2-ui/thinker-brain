"""Runs on GitHub's own computers. Brings the heavy open files that Thinker needs to this page's releases, in pieces that GitHub takes, and writes heavy/places.json with the size and the fingerprint of each.
What is here already isn't fetched again. No keys, no program code."""
import hashlib, json, os, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

ROOT, REPO, PIECE = Path(__file__).resolve().parent, os.environ.get("GITHUB_REPOSITORY", ""), 1_900_000_000
gh = lambda *a: subprocess.run(["gh", *a, "-R", REPO], capture_output=True, text=True)


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a): return None


def about(url):
    """Size and fingerprint, as the maker's page tells them."""
    try: head = urllib.request.build_opener(Stay).open(urllib.request.Request(url, method="HEAD"), timeout=60).headers
    except urllib.error.HTTPError as e:
        if e.code >= 400: raise
        head = e.headers
    mark = (head.get("X-Linked-Etag") or "").strip('"'); size = int(head.get("X-Linked-Size") or 0)
    if not size:
        with urllib.request.urlopen(url, timeout=60) as r: size = len(r.read())
    return size, mark if len(mark) == 64 else ""


def piece(url, a, b, to, h):
    """Bytes a to b, into a file and into the fingerprint of the whole."""
    for n in range(8):
        have = to.stat().st_size if to.exists() else 0
        if have >= b - a: break
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"Range": f"bytes={a + have}-{b - 1}", "User-Agent": "Thinker"}), timeout=60) as r, open(to, "ab") as f:
                if r.status != 206 and a + have: raise OSError("no pieces")
                while x := r.read(1 << 22): f.write(x)
        except OSError as e: print("   again:", e, flush=True); time.sleep(3 * (n + 1))
    assert to.stat().st_size == b - a, (url, to.stat().st_size, b - a)
    with open(to, "rb") as f:
        while x := f.read(1 << 22): h.update(x)


def shelf(name):
    """What lies in a release: {name: size}. The release is made when it isn't there yet."""
    got = gh("release", "view", name, "--json", "assets")
    if got.returncode:
        made = gh("release", "create", name, "--title", name.rsplit("-", 1)[0].title(), "--notes", "Open files that Thinker uses. Who made them and their licences: heavy/LICENCES.md", "--latest=false")
        assert not made.returncode, made.stderr
        return {}
    return {a["name"]: a["size"] for a in json.loads(got.stdout)["assets"]}


def main():
    listed, book = json.loads((ROOT / "list.json").read_text()), ROOT / "places.json"
    was = json.loads(book.read_text())["files"] if book.exists() else {}
    files, here, work = {}, {}, Path(os.environ.get("RUNNER_TEMP", "/tmp"))
    for x in listed:
        url, s = x["url"], x["shelf"]
        here.setdefault(s, None)
        if here[s] is None: here[s] = shelf(s)
        size, mark = about(url)
        old = was.get(url)
        if old and old["size"] == size and (not mark or old["sha256"] == mark) and all(here[s].get(n) == k for n, k in old["parts"]):
            files[url] = old; print("here already:", x["name"], flush=True); continue
        h, parts, cuts = hashlib.sha256(), [], list(range(0, size, PIECE)) + [size]
        for i, (a, b) in enumerate(zip(cuts, cuts[1:])):
            name = x["name"] + (f".{i + 1}" if len(cuts) > 2 else ""); f = work / name; f.unlink(missing_ok=True)
            piece(url, a, b, f, h)
            for n in range(5):
                up = gh("release", "upload", s, str(f), "--clobber")
                if not up.returncode: break
                print("   again:", up.stderr[-200:], flush=True); time.sleep(10 * (n + 1))
            assert not up.returncode, up.stderr
            f.unlink(); parts.append([name, b - a])
        assert not mark or h.hexdigest() == mark, "not the maker's file: " + url
        files[url] = {"size": size, "sha256": h.hexdigest(), "shelf": s, "parts": parts}; print(f"brought: {x['name']}, {size / 1e6:.1f} MB, {len(parts)} piece(s)", flush=True)
        book.write_text(json.dumps({"files": {**was, **files}}, indent=1))
    book.write_text(json.dumps({"files": files}, indent=1)); print(len(files), "files,", round(sum(f["size"] for f in files.values()) / 1e9, 1), "GB")


if __name__ == "__main__":
    main()
