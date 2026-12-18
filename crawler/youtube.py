"""Search public US-English YouTube pages and audit top-level availability."""

import argparse
import csv
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path
from typing import Any, Iterator
from urllib.error import HTTPError
from urllib.parse import quote_plus

from collect import fetch_page, request_text, tokens
from inventory import WORK


SEARCH = WORK / "search.csv"
AUDIT = WORK / "counts.csv"
FIELDS = ["case", "query", "rank", "id", "channel", "title", "age", "views", "duration"]
METADATA = [
    "id", "status", "channel", "title", "published", "duration_sec", "views",
    "displayed", "top", "english_cues", "pages", "observed_utc", "url", "description",
]
# A conservative language cue for triage, not an English annotation or a count
# of codable comments. Count only posts with at least three recognizable words.
ENGLISH = re.compile(
    r"\b(?:the|is|am|are|was|were|this|that|these|their|they|them|there|what|who|"
    r"how|why|have|has|not|should|will|would|if|when|but|just|with|for|her|him|"
    r"my|and|from|your|you|she|his|he|it|to|of|in|on|so|be|can|do|did|no|all|"
    r"people|stop|man|woman|killed|life|lives|rest|peace|god|poor|family|justice|"
    r"police|prayers|heart|praying|shame|sad|sorry|death|love|such|more|never)\b",
    re.I,
)


def nodes(value: Any, key: str) -> Iterator[dict[str, Any]]:
    """Walk JSON to find named YouTube objects.

    Args:
        value: JSON subtree.
        key: Object field to yield.

    Returns:
        Iterator of matching JSON objects.
    """
    if isinstance(value, list):
        for child in value:
            yield from nodes(child, key)
    if not isinstance(value, dict):
        return
    if key in value:
        yield value[key]
    for child in value.values():
        yield from nodes(child, key)


def label(value: dict[str, Any]) -> str:
    return value.get("simpleText") or "".join(
        run.get("text", "") for run in value.get("runs", [])
    )


def extract(html: str, name: str) -> dict[str, Any]:
    """Decode an embedded public page state.

    Args:
        html: UTF-8 YouTube page.
        name: Name of the JavaScript variable holding JSON.

    Returns:
        Parsed dictionary of the first matching assignment.
    """
    marker = re.search(rf"(?:var )?{name}\s*=\s*", html)
    if marker is None:
        raise ValueError(f"No {name} on page.")
    return json.JSONDecoder().raw_decode(html, marker.end())[0]


def search(term: str) -> list[dict[str, Any]]:
    """Collect public search metadata for one case and one query.

    Args:
        term: Case code, a colon, then the search query.

    Returns:
        Result rows including rank for deduplication and manual selection.
    """
    case, query = term.split(":", 1)
    url = "https://www.youtube.com/results?hl=en&gl=US&search_query=" + quote_plus(query)
    result = []
    for attempt in range(2):
        try:
            state = extract(request_text(url), "ytInitialData")
            for rank, item in enumerate(nodes(state, "videoRenderer"), 1):
                if not item.get("videoId"):
                    continue
                result.append({
                    "case": case,
                    "query": query,
                    "rank": rank,
                    "id": item["videoId"],
                    "channel": label(item.get("ownerText", {})),
                    "title": label(item.get("title", {})),
                    "age": label(item.get("publishedTimeText", {})),
                    "views": label(item.get("viewCountText", {})),
                    "duration": label(item.get("lengthText", {})),
                })
            if result:
                return result
        except (OSError, ValueError, HTTPException) as error:
            print(query, error, flush=True)
        time.sleep(1 + attempt)
    return result


def write_rows(path: Path, fields: list[str], records: list[dict[str, Any]]) -> None:
    """Append a batch of metadata; never store comment content.

    Args:
        path: Output metadata file.
        fields: Ordered CSV column names.
        records: Metadata to append.

    Returns:
        None. Creates the header on the first call.
    """
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        if handle.tell() == 0:
            writer.writeheader()
        writer.writerows(records)


def continuation(token: str, version: str) -> dict[str, Any]:
    """Use the project's public continuation reader for comments only.

    Args:
        token: A navigation cursor returned by the public page.
        version: Current public web client version.

    Returns:
        Public comment page. Retries transient connection errors once.
    """
    page = {"token": token, "version": version}
    try:
        return fetch_page(page)
    except HTTPError:
        raise
    except (OSError, HTTPException):
        time.sleep(2)
        return fetch_page(page)


def preview(body: str) -> str:
    """Prepare a short, transient language-check excerpt for the terminal.

    Args:
        body: A single nonempty top-level comment.

    Returns:
        Prefix with links, account mentions and long numbers suppressed.
    """
    cleaned = re.sub(r"https?://\S+|@\S+|\b\d{5,}\b", "…", body)
    return " ".join(cleaned.split())[:82]


def scan_top(
    cursor: str,
    version: str,
    cap: int,
    output: dict[str, Any],
) -> None:
    """Count usable newest-first roots, without opening a reply or saving text.

    Args:
        cursor: First page in newest-first order.
        version: Client version for the returned data.
        cap: Stop once a complete page takes the total above this threshold.
        output: Aggregate dictionary updated after each successfully read page.

    Returns:
        None. 'end' denotes no more pages and 'min' denotes a lower bound.
    """
    keys: set[str] = set()
    cursors: set[str] = set()
    while cursor and cursor not in cursors:
        cursors.add(cursor)
        page = continuation(cursor, version)
        commands = [
            item[key]
            for item in page.get("onResponseReceivedEndpoints", [])
            for key in ("reloadContinuationItemsCommand", "appendContinuationItemsAction")
            if key in item
        ]
        if not commands:
            raise ValueError("no continuation results")
        items = [
            node for command in commands for node in command.get("continuationItems", [])
        ]
        roots = [node for node in items if "commentThreadRenderer" in node]
        updates = page.get("frameworkUpdates", {}).get("entityBatchUpdate", {})
        mutations = updates.get("mutations", [])
        properties = [
            mutation.get("payload", {}).get("commentEntityPayload", {}).get("properties")
            for mutation in mutations
        ]
        if roots and not any(properties):
            raise ValueError("missing comment entities")
        if sum(bool(prop) for prop in properties) > len(roots):
            raise ValueError("unexpected extra comment entities")
        for prop in properties:
            if not prop or prop["commentId"] in keys:
                continue
            body = prop.get("content", {}).get("content", "").strip()
            if not body:
                continue
            keys.add(prop["commentId"])
            is_english_candidate = len(ENGLISH.findall(body)) >= 3
            output["english_cues"] += int(is_english_candidate)
            if "review" in output and len(output["review"]) < 14 and is_english_candidate:
                output["review"].append(preview(body))
        output["top"] = len(keys)
        output["pages"] += 1
        cursor = next((
            token for node in items
            for token in tokens(node.get("continuationItemRenderer"))
        ), "")
        if not cursor:
            output["status"] = "end" if keys else "empty"
            return
        if len(keys) >= cap:
            output["status"] = "min"
            return
        time.sleep(0.18)
    raise ValueError("cursor repeated")


def audit(key: str, cap: int, should_review: bool = False) -> dict[str, Any]:
    """Check metadata, reported count and nonempty top-level sample size.

    Args:
        key: Eleven-character public YouTube video ID.
        cap: Target number of distinct top-level posts to verify.
        should_review: Show up to 14 short excerpts in memory to check language.

    Returns:
        Aggregate counts and public video metadata with explicit error states.
    """
    if not re.fullmatch(r"[\w-]{11}", key) or cap < 1:
        raise ValueError(f"Invalid video ID {key!r} or nonpositive threshold {cap}.")
    url = f"https://www.youtube.com/watch?v={key}"
    result: dict[str, Any] = {
        "id": key,
        "url": url,
        "observed_utc": datetime.now(timezone.utc).isoformat(),
    }
    if should_review:
        result["review"] = []
    try:
        html = request_text(url + "&hl=en")
        player = extract(html, "ytInitialPlayerResponse")
        info = player.get("videoDetails", {})
        other = player.get("microformat", {}).get("playerMicroformatRenderer", {})
        result.update({
            "channel": info.get("author"),
            "title": info.get("title"),
            "views": info.get("viewCount"),
            "published": other.get("publishDate", other.get("uploadDate")),
            "duration_sec": info.get("lengthSeconds"),
            "description": " ".join(info.get("shortDescription", "").split())[:680],
        })
        if info.get("videoId", key) != key:
            raise ValueError("unexpected video id in page")
        section, marker, _ = html.partition('"sectionIdentifier":"comment-item-section"')
        seeds = re.findall(r'"continuationCommand":\{"token":"([^"]+)"', section)
        version = re.search(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"', html)
        if not marker or not seeds or not version:
            is_off = "comments are turned off" in html.lower()
            result["status"] = "off" if is_off else "no cursor"
            return result
        data = continuation(seeds[-1], version[1])
        header = next(nodes(data, "commentsHeaderRenderer"), {})
        if not header:
            message = " ".join(
                label(node.get("text", {})) for node in nodes(data, "messageRenderer")
            )
            result["status"] = message[:100] or "no header"
            return result
        result["displayed"] = label(header.get("countText", {}))
        options = header["sortMenu"]["sortFilterSubMenuRenderer"]["subMenuItems"]
        newest = next(
            option for option in options if "newest" in option.get("title", "").lower()
        )
        result.update({"pages": 0, "english_cues": 0, "top": 0})
        scan_top(
            next(tokens(newest)),
            version[1],
            cap,
            result,
        )
    except (ValueError, TypeError, KeyError, OSError, StopIteration, HTTPException) as error:
        result["status"] = f"{type(error).__name__} {str(error)[:90]}"
    return result


def main() -> None:
    """Run discovery queries or count top-level records.

    Returns:
        None. Saves only metadata and aggregate counts.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["find", "count"])
    parser.add_argument("items", nargs="+")
    parser.add_argument("--cap", type=int, default=200)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        if args.action == "find":
            for term, hits in zip(args.items, pool.map(search, args.items)):
                print(term, len(hits), flush=True)
                write_rows(SEARCH, FIELDS, hits)
            return
        futures = [
            pool.submit(
                audit,
                key,
                args.cap,
                args.review,
            )
            for key in args.items
        ]
        for future in as_completed(futures):
            item = future.result()
            excerpts = item.pop("review", [])
            write_rows(AUDIT, METADATA, [item])
            print(
                item["id"],
                item["status"],
                item.get("top"),
                "\n".join(["", *excerpts]),
                flush=True,
            )
            if "HTTP Error 429" in item["status"]:
                for pending in futures:
                    pending.cancel()
                break


if __name__ == "__main__":
    main()
