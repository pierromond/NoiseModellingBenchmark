#!/usr/bin/env python3
"""Build Montagne receiver and measurement GeoJSON from the raw campaigns.

The published level is ``niveau_db`` (with its absolute uncertainty
``u_abs_db``). When both are null, fall back to the siren level
``niveau_sirene_315_400hz_db`` and its IQR ``niveau_sirene_iqr_phases_db``.
Existing receiver PKs are preserved when a measurement is updated, so
published results remain aligned with the same receivers.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "benchmark/config/benchmark.json"
RAW = ROOT / "benchmark/input/montagne/measure/raw/mesures_l50_commun.geojson"
RECEIVERS = ROOT / "benchmark/input/montagne/RECEIVERS.geojson"
MEASURE = ROOT / "benchmark/input/montagne/measure/RECEIVERS_LEVEL.geojson"
PROJECT = ["cs2cs", "-f", "%.6f", "+proj=longlat", "+datum=WGS84",
           "+to", "+init=epsg:2154"]


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def project(coordinates: list[float]) -> list[float]:
    result = subprocess.run(
        PROJECT,
        input=f"{coordinates[0]} {coordinates[1]}\n",
        capture_output=True,
        check=True,
        text=True,
    )
    values = result.stdout.split()
    return [float(values[0]), float(values[1])]


def number(value):
    if value is None or value == "":
        return None
    return float(value)


def main() -> None:
    config = load(CONFIG)
    campaigns = config["models"]["montagne"]["campaigns"]
    campaign_by_date = {campaign["date"]: cid for cid, campaign in campaigns.items()}
    receivers = load(RECEIVERS)
    measure = load(MEASURE)
    raw_features = load(RAW)["features"]

    receivers_by_id = {
        str(feature["properties"].get("measurement_id")): feature
        for feature in receivers["features"]
    }
    measure_by_id = {
        str(feature["properties"].get("measurement_id")): feature
        for feature in measure["features"]
    }

    next_id = max((int(f["properties"]["PK"]) for f in receivers["features"]), default=0)
    valid_ids: set[str] = set()
    added = updated = 0

    for raw in raw_features:
        props = raw["properties"]
        measurement_id = str(props.get("point_id", ""))
        campagne = campaign_by_date.get(props.get("campagne_id"))
        if (campagne is None
                or not measurement_id
                or props.get("point_type") == "sonometre_reference"):
            continue

        level = props.get("niveau_db")
        if level is None or level == "":
            level = props.get("niveau_sirene_315_400hz_db")
            level_source = "niveau_sirene_315_400hz_db"
        else:
            level_source = "niveau_db"
        if level is None or level == "":
            continue

        uncertainty = props.get("u_abs_db")
        if uncertainty is None or uncertainty == "":
            uncertainty = props.get("niveau_sirene_iqr_phases_db")
            uncertainty_source = "niveau_sirene_iqr_phases_db"
        else:
            uncertainty_source = "u_abs_db"

        valid_ids.add(measurement_id)
        coordinates = project(raw["geometry"]["coordinates"])
        common = {
            "measurement_id": measurement_id,
            "campagne": campagne,
            "date": props["date"],
            "device": props.get("device"),
            "confiance": props.get("confiance"),
            "niveau_db": number(level),
            "niveau_source": level_source,
            "u_abs_db": number(uncertainty),
            "u_abs_source": uncertainty_source,
            "statut": props.get("statut"),
            "l50_400hz_db": number(props.get("l50_400hz_db")),
            "confTemperature_C": number(props.get("confTemperature_C")),
            "confHumidity_pct": number(props.get("confHumidity_pct")),
            "gps_n_fixes": number(props.get("gps_n_fixes")),
            "gps_dispersion_m": number(props.get("gps_dispersion_m")),
            "position_source": props.get("position_source"),
        }

        if measurement_id in receivers_by_id:
            feature = receivers_by_id[measurement_id]
            feature["properties"].update(common)
            feature["geometry"]["coordinates"] = coordinates
            updated += 1
        else:
            next_id += 1
            feature = {
                "type": "Feature",
                "properties": {"PK": next_id, **common},
                "geometry": {"type": "Point", "coordinates": coordinates},
            }
            receivers["features"].append(feature)
            receivers_by_id[measurement_id] = feature
            added += 1

        receiver_id = receivers_by_id[measurement_id]["properties"]["PK"]
        measured = {
            "IDRECEIVER": receiver_id,
            "LAEQ": round(float(level), 2),
            "campagne": campagne,
            "measurement_id": measurement_id,
            "metric": level_source,
            "u_abs_db": number(uncertainty),
            "u_abs_source": uncertainty_source,
            "statut": props.get("statut"),
            "device": props.get("device"),
        }
        if measurement_id in measure_by_id:
            feature = measure_by_id[measurement_id]
            feature["properties"].update(measured)
            feature["geometry"]["coordinates"] = coordinates
        else:
            feature = {
                "type": "Feature",
                "properties": measured,
                "geometry": {"type": "Point", "coordinates": coordinates},
            }
            measure["features"].append(feature)
            measure_by_id[measurement_id] = feature

    before_receivers = len(receivers["features"])
    before_measure = len(measure["features"])
    receivers["features"] = [
        f for f in receivers["features"]
        if str(f["properties"].get("measurement_id")) in valid_ids
    ]
    measure["features"] = [
        f for f in measure["features"]
        if str(f["properties"].get("measurement_id")) in valid_ids
    ]
    removed = (before_receivers - len(receivers["features"]),
               before_measure - len(measure["features"]))

    RECEIVERS.write_text(json.dumps(receivers, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    MEASURE.write_text(json.dumps(measure, ensure_ascii=False, separators=(",", ":")) + "\n",
                       encoding="utf-8")
    print(f"Measured points: {len(valid_ids)} valid "
          f"({added} added, {updated} updated, {removed[0]} receiver / "
          f"{removed[1]} measurement removed).")
    print(f"{len(receivers['features'])} input receivers, "
          f"{len(measure['features'])} measured points total.")


if __name__ == "__main__":
    main()
