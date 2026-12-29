"""Runs on GitHub's own computers. Brings the heavy open files that Thinker needs to this page's releases, in pieces that GitHub takes, and writes heavy/places.json with the size and the fingerprint of each.
What is here already isn't fetched again. No keys, no program code."""
import hashlib, json, os, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

ROOT, REPO, PIECE = Path(__file__).resolve().parent, os.environ.get("GITHUB_REPOSITORY", ""), 1_900_000_000
gh = lambda *a, timeout=300: subprocess.run(["gh", *a, "-R", REPO], capture_output=True, text=True, timeout=timeout)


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
    """What lies in a release: {name: (size, fingerprint)}. The release is made when it isn't there yet."""
    got = subprocess.run(["gh", "api", f"repos/{REPO}/releases/tags/{name}"], capture_output=True, text=True, timeout=120)
    if got.returncode:
        made = gh("release", "create", name, "--title", name.rsplit("-", 1)[0].title(), "--notes", "Open files that Thinker uses. Who made them and their licences: heavy/LICENCES.md", "--latest=false")
        assert not made.returncode, made.stderr
        return {}
    return {a["name"]: (a["size"], a.get("digest") or "") for a in json.loads(got.stdout)["assets"] if a["state"] == "uploaded"}


def bring(x, here, was):
    """One file: here already, or fetched in pieces and laid on the shelf. A piece that lies there with the same fingerprint isn't sent again."""
    url, s, work = x["url"], x["shelf"], Path(os.environ.get("RUNNER_TEMP", "/tmp"))
    size, mark = about(url); old = was.get(url)
    if old and old["size"] == size and (not mark or old["sha256"] == mark) and all(here.get(n, ("",))[0] == k for n, k in old["parts"]):
        print("here already:", x["name"], flush=True); return old
    h, parts, cuts = hashlib.sha256(), [], list(range(0, size, PIECE)) + [size]
    for i, (a, b) in enumerate(zip(cuts, cuts[1:])):
        name = x["name"] + (f".{i + 1}" if len(cuts) > 2 else ""); f = work / name; f.unlink(missing_ok=True); t = time.time()
        piece(url, a, b, f, h); mine = "sha256:" + hashlib.file_digest(open(f, "rb"), "sha256").hexdigest(); print(f"   {name}: fetched in {time.time() - t:.0f} s", flush=True)
        for n in range(6):
            if here.get(name) == (b - a, mine): break
            t = time.time()
            try:
                up = gh("release", "upload", s, str(f), "--clobber", timeout=900); bad = up.stderr[-200:] if up.returncode else ""
            except subprocess.TimeoutExpired: bad = "too slow"
            if not bad: print(f"   {name}: sent in {time.time() - t:.0f} s", flush=True); break
            print("   again:", bad, flush=True); time.sleep(10 * (n + 1))
        else: raise SystemExit("could not send " + name)
        f.unlink(); parts.append([name, b - a])
    assert not mark or h.hexdigest() == mark, "not the maker's file: " + url
    print(f"brought: {x['name']}, {size / 1e6:.1f} MB, {len(parts)} piece(s)", flush=True)
    return {"size": size, "sha256": h.hexdigest(), "shelf": s, "parts": parts}


def main():
    listed, book = json.loads((ROOT / "list.json").read_text()), ROOT / "places.json"; was = json.loads(book.read_text())["files"] if book.exists() else {}
    if sys.argv[1] == "shelves":                               # the releases themselves, once, before the others start
        for s in sorted({x["shelf"] for x in listed}): shelf(s)
        big = [i for i, x in enumerate(listed) if x.get("mb", 0) > 300 or x["url"].endswith(".gguf")]; print("lanes=" + json.dumps([str(i) for i in big] + ["rest"])); return
    if sys.argv[1] == "join":
        files = {}; [files.update(json.loads(f.read_text())) for f in sorted(Path(sys.argv[2]).rglob("*.json"))]; missing = [x["name"] for x in listed if x["url"] not in files]
        book.write_text(json.dumps({"files": {u: v for u, v in {**was, **files}.items() if u in {x["url"] for x in listed}}}, indent=1)); print(len(files), "files,", round(sum(f["size"] for f in files.values()) / 1e9, 1), "GB. Missing:", missing); return
    big = json.loads(os.environ["LANES"]); mine = [x for i, x in enumerate(listed) if (str(i) == sys.argv[1] if sys.argv[1] != "rest" else str(i) not in big)]
    here = {s: shelf(s) for s in {x["shelf"] for x in mine}}; out = {x["url"]: bring(x, here[x["shelf"]], was) for x in mine}
    Path("done").mkdir(exist_ok=True); Path(f"done/{sys.argv[1]}.json").write_text(json.dumps(out))


if __name__ == "__main__":
    main()
