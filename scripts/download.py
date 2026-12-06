import requests
import zipfile
import io
import os
import json
import xml.etree.ElementTree as ET
from datetime import datetime

URLS = [
    "http://feed.getrix.it/xml/12C22AD2-7740-46E9-9676-C051C9C6D674.zip",
    "http://feed.getrix.it/xml/4C65360F-1CB5-43C6-BA1B-6448DEEF2529.zip",
    "http://feed.getrix.it/xml/45AD2DB4-A85B-4238-A537-35259EFAB356.zip",
]

# Prezzi decisi dall'agenzia che vincono su quello del feed Getrix
# (IDImmobile -> prezzo in euro). Toglierli quando Getrix è allineato.
PRICE_OVERRIDES = {
    "193721163": 57000,  # Busto Garolfo, via Gramsci, bilocale (Gianfranco, WhatsApp 03/12/2026)
}

XML_DIR = "output/xml"
OUTPUT_JSON = "docs/feed.json"

os.makedirs(XML_DIR, exist_ok=True)
os.makedirs("docs", exist_ok=True)


def xml_to_dict(element):
    result = {}
    if element.attrib:
        result["@attributes"] = element.attrib
    children = list(element)
    if children:
        child_dict = {}
        for child in children:
            child_data = xml_to_dict(child)
            if child.tag in child_dict:
                if not isinstance(child_dict[child.tag], list):
                    child_dict[child.tag] = [child_dict[child.tag]]
                child_dict[child.tag].append(child_data)
            else:
                child_dict[child.tag] = child_data
        result.update(child_dict)
    text = (element.text or "").strip()
    if text:
        result["#text"] = text
    return result


# Feed del giorno prima: se un download fallisce si riusa quello, così gli
# annunci di quel feed non spariscono dal sito per un giorno.
previous = {}
try:
    with open(OUTPUT_JSON, encoding="utf-8") as f:
        previous = json.load(f).get("feeds", {})
except (OSError, ValueError):
    pass

all_data = {}
errors = []

for url in URLS:
    print(f"Scarico {url}...")
    try:
        r = requests.get(url, timeout=60)
        r.raise_for_status()

        z = zipfile.ZipFile(io.BytesIO(r.content))
        z.extractall(XML_DIR)
        print(f"  estratti: {z.namelist()}")

        found = {}
        for filename in z.namelist():
            if not filename.lower().endswith(".xml"):
                continue
            xml_path = os.path.join(XML_DIR, filename)
            tree = ET.parse(xml_path)
            root = tree.getroot()
            found[filename] = {
                "source_url": url,
                "root_tag": root.tag,
                "data": xml_to_dict(root),
            }
        if not found:
            raise ValueError("nessun file XML nello zip")
        all_data.update(found)

    except Exception as e:
        print(f"  ERRORE su {url}: {e}")
        errors.append({"url": url, "error": str(e)})
        kept = {k: v for k, v in previous.items() if v.get("source_url") == url}
        if kept:
            print(f"  tengo il feed precedente: {list(kept)}")
            all_data.update(kept)

def apply_price_overrides(feeds):
    for feed in feeds.values():
        immobili = feed.get("data", {}).get("Immobile", [])
        if isinstance(immobili, dict):
            immobili = [immobili]
        for im in immobili:
            pid = im.get("@attributes", {}).get("IDImmobile")
            if pid in PRICE_OVERRIDES:
                im["Prezzo"] = {"#text": f"{PRICE_OVERRIDES[pid]}.0000"}
                print(f"  prezzo forzato per {pid}: {PRICE_OVERRIDES[pid]}")


apply_price_overrides(all_data)

output = {
    "generated_at": datetime.utcnow().isoformat() + "Z",
    "feeds": all_data,
    "errors": errors,
}

with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
    json.dump(output, f, ensure_ascii=False, indent=2)

print(f"\nFatto! JSON salvato in {OUTPUT_JSON}")
if errors:
    print(f"  {len(errors)} URL falliti: {[e['url'] for e in errors]}")
