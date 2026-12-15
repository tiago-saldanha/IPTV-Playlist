import re
import copy
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET

from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent

PLAYLIST = ROOT / "playlist.m3u"
OUTPUT = ROOT / "epg.xml"

BASE_URL = (
    "https://raw.githubusercontent.com/"
    "limaalef/BrazilTVEPG/main/"
)

SOURCES = [
    BASE_URL + "claro.xml",
    BASE_URL + "vivoplay.xml",
    BASE_URL + "epg.xml",
    BASE_URL + "plutotv.xml",
    BASE_URL + "maissbt.xml",
    BASE_URL + "globo.xml",
]


def normalize(value):
    value = unicodedata.normalize("NFKD", value)
    value = value.encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9+]", "", value.lower())


def read_playlist():
    channels = {}

    for line in PLAYLIST.read_text(
        encoding="utf-8-sig"
    ).splitlines():

        if not line.startswith("#EXTINF:"):
            continue

        attrs = dict(
            re.findall(r'([\w-]+)="([^"]*)"', line)
        )

        channel_id = attrs.get("tvg-id")

        if not channel_id:
            continue

        channels[channel_id] = {
            "name": attrs.get("tvg-name") or channel_id,
            "logo": attrs.get("tvg-logo", ""),
        }

    return channels


def download_xml(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "IPTV-Playlist/1.0"}
    )

    with urllib.request.urlopen(
        request, timeout=60
    ) as response:
        return ET.fromstring(response.read())


def is_current(programme):
    stop = programme.get("stop", "")

    try:
        end = datetime.strptime(
            stop, "%Y%m%d%H%M%S %z"
        )
        return end > datetime.now(timezone.utc)

    except ValueError:
        return False


def generate_epg():
    channels = read_playlist()

    if not channels:
        raise RuntimeError("No channels found in playlist.")

    output = ET.Element(
        "tv",
        {"generator-info-name": "IPTV Playlist"}
    )

    matched = set()
    programme_count = 0
    programmes = []

    for channel_id, data in channels.items():
        channel = ET.SubElement(
            output, "channel", id=channel_id
        )

        ET.SubElement(
            channel, "display-name"
        ).text = data["name"]

        if data["logo"]:
            ET.SubElement(
                channel, "icon", src=data["logo"]
            )

    for url in SOURCES:
        print(f"Downloading: {url}")

        try:
            source = download_xml(url)
        except Exception as error:
            print(f"Source unavailable: {error}")
            continue

        source_channels = defaultdict(set)
        source_programmes = defaultdict(list)

        for channel in source.findall("channel"):
            source_id = channel.get("id")

            if not source_id:
                continue

            source_channels[
                normalize(source_id)
            ].add(source_id)

            for name in channel.findall("display-name"):
                if name.text:
                    source_channels[
                        normalize(name.text)
                    ].add(source_id)

        for programme in source.findall("programme"):
            if is_current(programme):
                source_programmes[
                    programme.get("channel")
                ].append(programme)

        for channel_id, data in channels.items():

            if channel_id in matched:
                continue

            candidates = source_channels.get(
                normalize(channel_id), set()
            )

            if not candidates:
                candidates = source_channels.get(
                    normalize(data["name"]), set()
                )

            if len(candidates) != 1:
                continue

            source_id = next(iter(candidates))
            entries = source_programmes.get(source_id, [])

            if not entries:
                continue

            seen = set()

            for entry in entries:
                key = (
                    entry.get("start"),
                    entry.get("stop"),
                    entry.findtext("title")
                )

                if key in seen:
                    continue

                seen.add(key)

                programme = copy.deepcopy(entry)
                programme.set("channel", channel_id)

                programmes.append(programme)
                programme_count += 1

            matched.add(channel_id)

            print(
                f"Matched: {data['name']} "
                f"({len(seen)} programmes)"
            )

    if programme_count == 0:
        raise RuntimeError(
            "No programmes found. Existing EPG preserved."
        )

    programmes.sort(
        key=lambda p: (
            p.get("channel", ""),
            p.get("start", "")
        )
    )

    output.extend(programmes)

    tree = ET.ElementTree(output)
    ET.indent(tree, space="  ")

    temporary = OUTPUT.with_suffix(".tmp")

    tree.write(
        temporary,
        encoding="utf-8",
        xml_declaration=True
    )

    temporary.replace(OUTPUT)

    print("\n--- EPG Summary ---")
    print(f"Total channels: {len(channels)}")
    print(f"Matched channels: {len(matched)}")
    print(f"Total programmes: {programme_count}")

    for channel_id in channels.keys() - matched:
        print(f"Unmatched: {channels[channel_id]['name']}")


if __name__ == "__main__":
    generate_epg()