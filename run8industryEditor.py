#!/usr/bin/env python3
"""
run8industryEditor - browser-based editor for Run8 industry configuration files.

    python run8industryEditor.py <config.ini> [--industry-file FILE] [--port 8010]

Reads the same multi-region INI as the Track Mapper (regions, route prefixes,
tile grid), draws the track in the Mapper's tile-world coordinates with
alternating segment colours, and opens / edits / saves *.ind files.

The server reads and writes files on this machine, so it only listens on
127.0.0.1 and every API call needs the per-run token embedded in the page.
"""

import argparse
import json
import os
import secrets
import shutil
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import ind_file
from config_parser import ConfigError, TileBasedConfig, parse_config
from explore_signalHeadDb import SignalDatabase
from explore_trackdb import TrackDatabase
from region_extractor import (convert_run8_to_tile_coords, extract_mileposts,
                              extract_sections, extract_signals)

APP_DIR = Path(__file__).resolve().parent
PAGE_FILE = APP_DIR / "industry_editor.html"
LEAFLET_DIR = APP_DIR / "vendor" / "leaflet"
MAX_BODY = 64 * 1024 * 1024
JOIN_TOLERANCE_M = 2.0  # path ends this close are treated as connected segments


def assign_shades(section_paths):
    """Give touching sections different shade numbers (0, 1, then 2+ at junctions).

    section_paths: {section_id: [[(x, y), ...], ...]}
    """
    cells = {}  # grid cell -> [(x, y, section_id)]
    neighbours = {sid: set() for sid in section_paths}
    for sid, paths in section_paths.items():
        for path in paths:
            for x, y in (path[0], path[-1]):
                cx, cy = int(x // JOIN_TOLERANCE_M), int(y // JOIN_TOLERANCE_M)
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        for ox, oy, other in cells.get((cx + dx, cy + dy), ()):
                            if other != sid and abs(ox - x) <= JOIN_TOLERANCE_M \
                                    and abs(oy - y) <= JOIN_TOLERANCE_M:
                                neighbours[sid].add(other)
                                neighbours[other].add(sid)
                cells.setdefault((cx, cy), []).append((x, y, sid))

    shades = {}
    # Breadth-first along the track so plain runs alternate cleanly 0/1/0/1.
    for start in sorted(section_paths):
        if start in shades:
            continue
        queue, seen = [start], {start}
        for sid in queue:
            used = {shades[n] for n in neighbours[sid] if n in shades}
            shade = 0
            while shade in used:
                shade += 1
            shades[sid] = shade
            for n in sorted(neighbours[sid]):
                if n not in seen and n not in shades:
                    seen.add(n)
                    queue.append(n)
    return shades


def merge_stacks(signals):
    """One record per physical mast, in map coordinates.

    The extractor emits a record listing every head of a stack plus a solo record
    for each of those heads (same rule as the Mapper's renderSignals).
    """
    stacked = {i for s in signals if len(s.stacked_ids) > 1 for i in s.stacked_ids}
    out, seen = [], set()
    for s in signals:
        if len(s.stacked_ids) > 1:
            ids = tuple(sorted(s.stacked_ids))
            if ids in seen:
                continue
            seen.add(ids)
        elif s.id in stacked:
            continue
        # In tile mode extract_signals puts world x in .lat and world y in .lon.
        out.append({"y": round(s.lon, 2), "x": round(s.lat, 2), "rot": round(s.rotation, 1),
                    "type": s.signal_type, "ids": list(s.stacked_ids), "model": s.model_name})
    return out


def switch_legs(section, extracted, point):
    """The two routes through a switch section, indexed as .ind directions are.

    Leg 0 is the pair of nodes 0-1 and leg 1 the pair 2-3, so an industry entry
    with direction d lies on leg d // 2. The pair holding the reverse-path node is
    the diverging one; which pair that is varies from switch to switch.
    point(node) gives the node's [y, x] map position. Returns None if the legs
    cannot be told apart.
    """
    reverse = next((i // 2 for i, n in enumerate(section.nodes) if n.is_reverse_path), None)
    if len(section.nodes) != 4 or reverse is None or not extracted.path_legs:
        return None
    legs = []
    for pair in (0, 1):
        diverging = pair == reverse
        paths = [[[round(y, 2), round(x, 2)] for x, y in path]
                 for path, is_diverging in zip(extracted.paths, extracted.path_legs)
                 if path and bool(is_diverging) == diverging]
        if not paths:
            return None
        legs.append({"paths": paths, "diverging": diverging,
                     "len_ft": round(section.nodes[2 * pair].arcLen_meters * 3.28084, 1),
                     "ends": [point(n) for n in section.nodes[2 * pair:2 * pair + 2]]})
    return legs


class TrackStore:
    """Per-region track geometry and signals, extracted on first request and cached."""

    def __init__(self, config):
        self.tile = config.tile_based or TileBasedConfig()
        self.regions = {r.route_prefix: r for r in config.regions}
        self.colors = config.colors
        self._cache = {}
        self._signals = {}
        self._mileposts = {}
        self._lock = threading.Lock()

    def mileposts_json(self, prefix):
        """Serialized [{y, x, label}] for a region ([] if it has no milepost file)."""
        with self._lock:
            if prefix not in self._mileposts:
                database = self.regions[prefix].milepost_database
                posts = []
                if database.exists():
                    # In tile mode the extractor puts world x in .lat and world y in .lon.
                    posts = [{"y": round(m.lon, 2), "x": round(m.lat, 2), "label": m.label}
                             for m in extract_mileposts(str(database), None, self.tile)]
                self._mileposts[prefix] = json.dumps(posts, separators=(",", ":")).encode()
            return self._mileposts[prefix]

    def signals_json(self, prefix):
        """Serialized signal masts for a region ([] for dark territory)."""
        with self._lock:
            if prefix not in self._signals:
                database = self.regions[prefix].signal_database
                masts = []
                if database.exists():
                    masts = merge_stacks(extract_signals(
                        SignalDatabase(str(database)), None, self.tile))
                self._signals[prefix] = json.dumps(masts, separators=(",", ":")).encode()
            return self._signals[prefix]

    def region_list(self):
        return [{"prefix": r.route_prefix, "id": r.id, "name": r.display_name,
                 "enabled": r.enabled_by_default,
                 "available": r.track_database.exists()}
                for r in self.regions.values()]

    def sections_json(self, prefix):
        """Serialized track for a region.

        [{id, paths: [[[y, x], ...]], len_ft, sw, shade, next, ends | legs}]. ends are
        the positions of nodes 0 and 1; switches carry legs (see switch_legs) instead.
        """
        with self._lock:
            if prefix not in self._cache:
                region = self.regions[prefix]
                print(f"Loading track: {region.display_name} ({region.track_database})")
                database = TrackDatabase(str(region.track_database))
                sections = extract_sections(database, None, self.tile)
                shades = assign_shades(
                    {s.id: [p for p in s.paths if p] for s in sections})
                ids = {s.id for s in sections}
                links = {t.index: sorted({n for n in t.next_section if n in ids and n != t.index})
                         for t in database.sections}
                raw = {t.index: t for t in database.sections}

                def point(node):
                    x, y = convert_run8_to_tile_coords(
                        node.position[0], node.position[2], node.tile_index,
                        self.tile.home_tile, self.tile.tile_width, self.tile.tile_height)
                    return [round(y, 2), round(x, 2)]
                out = []
                for s in sections:
                    paths = [[[round(y, 2), round(x, 2)] for x, y in p]
                             for p in s.paths if p]
                    if not paths:
                        continue
                    entry = {"id": s.id, "paths": paths, "len_ft": s.length_ft,
                             "sw": bool(s.is_switch), "shade": shades[s.id],
                             "next": links.get(s.id, [])}
                    legs = switch_legs(raw[s.id], s, point) if s.is_switch else None
                    if legs:
                        entry["legs"] = legs
                        entry["len_ft"] = next(
                            (g["len_ft"] for g in legs if not g["diverging"]), s.length_ft)
                    else:
                        entry["ends"] = [point(n) for n in raw[s.id].nodes[:2]]
                    out.append(entry)
                self._cache[prefix] = json.dumps(out, separators=(",", ":")).encode()
            return self._cache[prefix]


def _ind_path(text):
    """Resolve a client-supplied path, allowing only *.ind files."""
    if not text or not str(text).strip():
        raise ValueError("No file name given")
    path = Path(str(text).strip().strip('"')).expanduser().resolve()
    if path.suffix.lower() != ".ind":
        raise ValueError("Industry files must end in .ind")
    return path


def open_industry_file(text):
    path = _ind_path(text)
    mtime = path.stat().st_mtime_ns
    doc = ind_file.loads(path.read_bytes())
    return {"path": str(path), "mtime": str(mtime), "doc": doc}


class SaveConflict(Exception):
    pass


def save_industry_file(text, doc, mtime=None, force=False):
    """Write doc to text's path.

    mtime is what the client saw when it opened/saved that file; None means the
    client has not opened it, so replacing an existing file needs force=True.
    The previous contents go to <file>.bak, and the first-ever contents are also
    kept in <file>.orig.
    """
    path = _ind_path(text)
    if not path.parent.is_dir():
        raise ValueError(f"Folder does not exist: {path.parent}")
    data = ind_file.dumps(doc)
    ind_file.loads(data)  # never write something we could not read back

    if path.exists():
        if not force:
            if mtime is None:
                raise SaveConflict(f"{path.name} already exists. Replace it?")
            if str(path.stat().st_mtime_ns) != str(mtime):
                raise SaveConflict(f"{path.name} changed on disk since you opened it. "
                                   "Overwrite those changes?")
        original = path.with_name(path.name + ".orig")
        if not original.exists():
            shutil.copy2(path, original)
        shutil.copy2(path, path.with_name(path.name + ".bak"))

    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(data)
    os.replace(temp, path)
    return {"path": str(path), "mtime": str(path.stat().st_mtime_ns)}


def browse(text, fallback):
    folder = Path(text).expanduser() if text else fallback
    if not folder.is_dir():
        folder = fallback
    folder = folder.resolve()
    dirs, files = [], []
    for entry in folder.iterdir():
        try:
            if entry.is_dir():
                dirs.append(entry.name)
            elif entry.suffix.lower() == ".ind":
                files.append(entry.name)
        except OSError:
            continue
    return {"dir": str(folder),
            "parent": str(folder.parent) if folder.parent != folder else None,
            "dirs": sorted(dirs, key=str.lower),
            "files": sorted(files, key=str.lower)}


class Handler(BaseHTTPRequestHandler):
    server_version = "run8industryEditor"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj).encode())

    def _error(self, code, message):
        self._json({"error": message}, code)

    def _local_host(self):
        # Reject DNS-rebinding: the browser must be addressing us as localhost.
        host = self.headers.get("Host", "")
        port = self.server.server_address[1]
        return host in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _authorized(self):
        return secrets.compare_digest(
            self.headers.get("X-Editor-Token", "").encode("utf-8", "replace"),
            self.server.token.encode())

    def do_GET(self):
        if not self._local_host():
            return self._error(403, "Forbidden")
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == "/":
                page = PAGE_FILE.read_text(encoding="utf-8")
                page = page.replace("__EDITOR_TOKEN__", self.server.token)
                return self._send(200, page.encode(), "text/html; charset=utf-8")
            if url.path in ("/leaflet/leaflet.js", "/leaflet/leaflet.css"):
                name = url.path.rsplit("/", 1)[1]
                ctype = "text/css" if name.endswith(".css") else "application/javascript"
                return self._send(200, (LEAFLET_DIR / name).read_bytes(), ctype)
            if not url.path.startswith("/api/"):
                return self._error(404, "Not found")
            if not self._authorized():
                return self._error(403, "Session expired - reload the page")
            if url.path == "/api/state":
                return self._json(self.server.state)
            tracks = self.server.tracks
            layers = {"/api/track": tracks.sections_json, "/api/signals": tracks.signals_json,
                      "/api/mileposts": tracks.mileposts_json}
            if url.path in layers:
                prefix = int(query.get("prefix", ""))
                if prefix not in tracks.regions:
                    return self._error(404, "Unknown region")
                return self._send(200, layers[url.path](prefix))
            if url.path == "/api/browse":
                return self._json(browse(query.get("dir"), self.server.browse_dir))
            return self._error(404, "Not found")
        except Exception as e:  # report to the page rather than dropping the connection
            return self._error(500, f"{type(e).__name__}: {e}")

    def do_POST(self):
        if not self._local_host() or not self._authorized():
            return self._error(403, "Session expired - reload the page")
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= MAX_BODY:
                return self._error(413, "Request too large or empty")
            body = json.loads(self.rfile.read(length))
            if self.path == "/api/open":
                return self._json(open_industry_file(body.get("path")))
            if self.path == "/api/save":
                result = save_industry_file(body.get("path"), body.get("doc"),
                                            body.get("mtime"), bool(body.get("force")))
                print(f"Saved {result['path']}")
                return self._json(result)
            return self._error(404, "Not found")
        except SaveConflict as e:
            return self._error(409, str(e))
        except (ValueError, OSError) as e:  # includes IndFileError and bad JSON
            return self._error(400, str(e))
        except Exception as e:
            return self._error(500, f"{type(e).__name__}: {e}")


class EditorServer(ThreadingHTTPServer):
    # On Windows, address reuse would let a second editor silently share the port.
    allow_reuse_address = os.name != "nt"


def make_server(config, config_dir, port=8010, industry_file=None):
    server = EditorServer(("127.0.0.1", port), Handler)
    server.token = secrets.token_urlsafe(24)
    server.tracks = TrackStore(config)

    default = Path(industry_file) if industry_file else None
    if default is None and (config.industry_file or str(config.region_dir) != "."):
        default = Path(config.industry_db)
    server.browse_dir = (default.parent if default and default.parent.is_dir()
                         else Path(config_dir))
    server.state = {
        "name": config.name,
        "regions": server.tracks.region_list(),
        "default_file": str(default.resolve()) if default and default.is_file() else None,
        "car_types": ind_file.CAR_TYPES,
        "signal_style": {
            "size_m": config.signal_size_m,
            "show_intermediate": config.signal_show_intermediate,
            "absolute": config.colors.signal_absolute,
            "intermediate": config.colors.signal_intermediate,
            "border": config.colors.signal_border_single,
        },
    }
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description="Edit Run8 industry configuration files.")
    parser.add_argument("config", help="Track Mapper multi-region .ini file")
    parser.add_argument("--industry-file", help="Industry file to open at startup "
                        "(default: the one named by the config)")
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)

    try:
        config = parse_config(args.config, require_source_files=False)
    except ConfigError as e:
        sys.exit(f"Config error: {e}")
    missing = [r.display_name for r in config.regions if not r.track_database.exists()]
    if len(missing) == len(config.regions):
        sys.exit("No region has a TrackDatabase.r8 - check the config's directories.")
    for name in missing:
        print(f"Warning: no track database for region {name}")

    try:
        server = make_server(config, Path(args.config).resolve().parent,
                             args.port, args.industry_file)
    except OSError as e:
        sys.exit(f"Could not use port {args.port} ({e}).\n"
                 "Is the editor already running? Close it, or pass --port with another number.")
    url = f"http://localhost:{server.server_address[1]}/"
    print(f"run8industryEditor running at {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
