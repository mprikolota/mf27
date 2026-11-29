#!/usr/bin/env python3
"""
Export energy metrics from Home Assistant integrated into exact Watt-hours (Wh)
for each 15-minute interval, plus average/peak power, battery SOC, and financial cost.

Usage:
    python3 scripts/export_energy_history.py --days 7 --output data/energy_history_15min.csv
"""

import os
import sys
import json
import csv
import argparse
from datetime import datetime, timedelta, timezone
import urllib.request
import urllib.parse
import urllib.error

ENTITIES = {
    # Grid
    "grid_power": "sensor.tibber_pulse_mf27_power",
    "grid_production": "sensor.tibber_pulse_mf27_power_production",
    "grid_price": "sensor.electricity_price_mf27",
    "price_level": "sensor.mf27_current_price_level",
    
    # House load
    "house_load": "sensor.total_house_load",
    
    # PV Generation (W)
    "pv_qcells": "sensor.qcells_inverter_dc_pv_power_sum",
    "pv_anker": "sensor.solarbank_2_e1600_pro_solar_power",
    "pv_marstek": "sensor.marstek_garage_total_pv_power",
    
    # Battery Power (W) [Negative = discharging, Positive = charging]
    "bat_power_qcells": "sensor.qcells_inverter_dc_battery_power_total",
    "bat_power_anker": "sensor.solarbank_2_e1600_pro_battery_power",
    "bat_power_marstek": "sensor.marstek_garage_battery_power",
    
    # Battery SOC (%) [Level at end of interval]
    "soc_qcells": "sensor.qcells_bms_energy_soc",
    "soc_anker": "sensor.solarbank_2_e1600_pro_state_of_charge",
    "soc_marstek": "sensor.hame_energy_jpls_8h_009c1732de0f_battery_soc",
    
    # EV Chargers (W)
    "ev_soul": "sensor.smart_plug_2212092775568151080548e1e9b27a77_power",
    "ev_niro": "sensor.smart_plug_1908213466478425185548e1e9022289_power",
}

FEEDIN_TARIFF_EUR = 0.082  # Fixed German EEG feed-in tariff 8.2 ct/kWh

def load_ha_credentials():
    """Load HA URL and Token from mcp_config.json or env vars."""
    url = os.environ.get("HA_URL")
    token = os.environ.get("HA_TOKEN")
    
    if not (url and token):
        config_path = os.path.expanduser("~/.gemini/config/mcp_config.json")
        if os.path.exists(config_path):
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    ha_server = data.get("mcpServers", {}).get("homeassistant", {})
                    env = ha_server.get("env", {})
                    url = url or env.get("HA_URL")
                    token = token or env.get("HA_TOKEN")
            except Exception as e:
                print(f"Warning: could not read mcp_config.json: {e}", file=sys.stderr)
                
    url = url or "http://192.168.178.32:8123"
    if "homeassistant.local" in url:
        url = url.replace("homeassistant.local", "192.168.178.32")
    return url.rstrip("/"), token

def fetch_history_batch(base_url, token, entity_ids, start_dt, end_dt):
    """
    Fetch raw history for a list of entities in a single batched HTTP request.
    Returns dict: {entity_id: [raw_state_objects]}
    """
    start_iso = start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    end_iso = end_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    filter_str = urllib.parse.quote(",".join(entity_ids), safe=",")
    endpoint = (
        f"{base_url}/api/history/period/{start_iso}"
        f"?filter_entity_id={filter_str}&end_time={end_iso}&significant_changes_only=0"
    )
    
    req = urllib.request.Request(endpoint, headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    })
    
    result = {eid: [] for eid in entity_ids}
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, list):
                for entity_series in data:
                    if entity_series and isinstance(entity_series, list):
                        eid = entity_series[0].get("entity_id")
                        if eid in result:
                            result[eid] = entity_series
    except Exception as e:
        print(f"Error fetching batch ({start_iso} -> {end_iso}): {e}", file=sys.stderr)
    return result

def parse_iso(ts_str):
    """Parse ISO timestamp with timezone support."""
    if not ts_str:
        return None
    clean_ts = ts_str.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(clean_ts)
    except ValueError:
        return None

def clean_and_sort_points(raw_points):
    """Filter out invalid states and sort by timestamp."""
    cleaned = []
    for pt in raw_points:
        dt = parse_iso(pt.get("last_updated") or pt.get("last_changed"))
        state = pt.get("state")
        if dt and state not in (None, "unavailable", "unknown"):
            cleaned.append((dt, state))
    cleaned.sort(key=lambda x: x[0])
    return cleaned

def integrate_interval_power(points, t_start, t_end, separate_directions=False):
    """
    Time-weighted integration of power (W) over [t_start, t_end] into Watt-hours (Wh).
    Returns:
        If separate_directions=False: (energy_wh, peak_w)
        If separate_directions=True:  (pos_wh, neg_wh, peak_w)
    """
    if not points:
        if separate_directions:
            return 0.0, 0.0, 0.0
        return 0.0, 0.0
        
    # Find active value at t_start (carry over last known state <= t_start)
    cur_val = 0.0
    found_before = False
    for t, s in points:
        if t <= t_start:
            try:
                cur_val = float(s)
                found_before = True
            except (ValueError, TypeError):
                pass
        else:
            break
            
    # If no point existed before t_start, seed with earliest known value if it's within the interval
    if not found_before:
        for t, s in points:
            if t < t_end:
                try:
                    cur_val = float(s)
                except (ValueError, TypeError):
                    pass
                break
            
    cur_t = t_start
    total_pos_wh = 0.0
    total_neg_wh = 0.0
    peak_val = cur_val
    
    for t, s in points:
        if t <= t_start:
            continue
        if t >= t_end:
            break
            
        try:
            val = float(s)
        except (ValueError, TypeError):
            continue
            
        dt_h = (t - cur_t).total_seconds() / 3600.0
        if cur_val >= 0:
            total_pos_wh += cur_val * dt_h
        else:
            total_neg_wh += abs(cur_val) * dt_h
            
        peak_val = max(peak_val, cur_val)
        cur_t = t
        cur_val = val
        
    # Final segment to t_end
    if cur_t < t_end:
        dt_h = (t_end - cur_t).total_seconds() / 3600.0
        if cur_val >= 0:
            total_pos_wh += cur_val * dt_h
        else:
            total_neg_wh += abs(cur_val) * dt_h
        peak_val = max(peak_val, cur_val)
        
    if separate_directions:
        return round(total_pos_wh, 2), round(total_neg_wh, 2), round(peak_val, 1)
    return round(total_pos_wh + total_neg_wh, 2), round(peak_val, 1)

def get_end_of_interval_state(points, t_end):
    """Get the state/value at the end of the interval (fuel gauge / level)."""
    if not points:
        return None
    val = None
    for t, s in points:
        if t <= t_end:
            val = s
        else:
            break
    if val is None and points:
        val = points[0][1]
    try:
        return round(float(val), 2)
    except (ValueError, TypeError):
        return val

def main():
    parser = argparse.ArgumentParser(description="Export Home Assistant energy data integrated into 15-min Wh intervals")
    parser.add_argument("--days", type=int, default=7, help="Number of days of history to fetch (default: 7)")
    parser.add_argument("--interval-min", type=int, default=15, help="Bucket interval in minutes (default: 15)")
    parser.add_argument("--output", type=str, default="data/energy_history_15min.csv", help="Output CSV path")
    args = parser.parse_args()
    
    base_url, token = load_ha_credentials()
    if not token:
        print("Error: No HA access token found. Set HA_TOKEN or check mcp_config.json.", file=sys.stderr)
        sys.exit(1)
        
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    minute_bucket = (now.minute // args.interval_min) * args.interval_min
    end_dt = now.replace(minute=minute_bucket)
    start_dt = end_dt - timedelta(days=args.days)
    
    # Look back 2 hours before start_dt so initial states are accurately populated
    fetch_start_dt = start_dt - timedelta(hours=2)
    
    # Generate interval buckets: [(t_start, t_end), ...]
    intervals = []
    cur = start_dt
    step = timedelta(minutes=args.interval_min)
    while cur < end_dt:
        intervals.append((cur, cur + step))
        cur += step
        
    print(f"Collecting & integrating energy data from {start_dt.strftime('%Y-%m-%d %H:%M UTC')} to {end_dt.strftime('%Y-%m-%d %H:%M UTC')} ({len(intervals)} intervals @ {args.interval_min}m)...")
    
    all_entity_ids = list(ENTITIES.values())
    raw_by_eid = {eid: [] for eid in all_entity_ids}
    
    # Fetch all entities in batched daily chunks (7 requests instead of 112)
    chunk_start = fetch_start_dt
    day_num = 1
    while chunk_start < end_dt:
        chunk_end = min(chunk_start + timedelta(days=1), end_dt)
        print(f"Fetching batch chunk {day_num}: {chunk_start.strftime('%Y-%m-%d %H:%M')} -> {chunk_end.strftime('%Y-%m-%d %H:%M')} UTC...")
        batch = fetch_history_batch(base_url, token, all_entity_ids, chunk_start, chunk_end)
        for eid, pts in batch.items():
            raw_by_eid[eid].extend(pts)
        chunk_start = chunk_end
        day_num += 1
        
    raw_entity_points = {
        key: clean_and_sort_points(raw_by_eid[eid])
        for key, eid in ENTITIES.items()
    }
        
    print("\nIntegrating raw power samples into Wh per interval...")
    
    fieldnames = [
        "timestamp_start_local",
        "timestamp_end_local",
        "duration_min",
        
        # Grid
        "grid_import_wh",
        "grid_export_wh",
        "grid_net_wh",
        "grid_power_avg_w",
        
        # Tariffs & Cost
        "electricity_price_eur_kwh",
        "price_level",
        "interval_cost_eur",
        
        # House load
        "house_load_wh",
        "house_load_calc_wh",
        "house_load_avg_w",
        "house_load_peak_w",
        
        # PV Generation (Wh)
        "pv_qcells_wh",
        "pv_anker_wh",
        "pv_marstek_wh",
        "pv_total_wh",
        "pv_total_avg_w",
        
        # Battery Energy (Wh)
        "bat_qcells_charge_wh",
        "bat_qcells_discharge_wh",
        "bat_anker_charge_wh",
        "bat_anker_discharge_wh",
        "bat_marstek_charge_wh",
        "bat_marstek_discharge_wh",
        "bat_total_charge_wh",
        "bat_total_discharge_wh",
        
        # Battery SOC (%) at interval end
        "soc_qcells_end_pct",
        "soc_anker_end_pct",
        "soc_marstek_end_pct",
        
        # EV Chargers (Wh & EUR)
        "ev_soul_wh",
        "ev_niro_wh",
        "ev_total_wh",
        "ev_soul_cost_eur",
        "ev_niro_cost_eur",
    ]
    
    rows = []
    
    for t_start, t_end in intervals:
        # 1. Grid
        grid_pos_wh, grid_neg_wh, _ = integrate_interval_power(raw_entity_points["grid_power"], t_start, t_end, separate_directions=True)
        prod_wh, _ = integrate_interval_power(raw_entity_points["grid_production"], t_start, t_end)
        grid_export_wh = max(grid_neg_wh, prod_wh)
        grid_import_wh = grid_pos_wh
        grid_net_wh = round(grid_import_wh - grid_export_wh, 2)
        grid_power_avg_w = round(grid_net_wh * (60.0 / args.interval_min), 1)
        
        # 2. Price
        price_val = get_end_of_interval_state(raw_entity_points["grid_price"], t_end)
        price_float = float(price_val) if price_val is not None else 0.45
        price_lvl = get_end_of_interval_state(raw_entity_points["price_level"], t_end) or "normal"
        
        interval_cost = (grid_import_wh / 1000.0) * price_float - (grid_export_wh / 1000.0) * FEEDIN_TARIFF_EUR
        
        # 3. PV Generation
        qcells_wh, _ = integrate_interval_power(raw_entity_points["pv_qcells"], t_start, t_end)
        anker_wh, _ = integrate_interval_power(raw_entity_points["pv_anker"], t_start, t_end)
        marstek_wh, _ = integrate_interval_power(raw_entity_points["pv_marstek"], t_start, t_end)
        pv_total_wh = round(qcells_wh + anker_wh + marstek_wh, 2)
        pv_avg_w = round(pv_total_wh * (60.0 / args.interval_min), 1)
        
        # 4. Battery Power
        qc_chg_wh, qc_dis_wh, _ = integrate_interval_power(raw_entity_points["bat_power_qcells"], t_start, t_end, separate_directions=True)
        an_chg_wh, an_dis_wh, _ = integrate_interval_power(raw_entity_points["bat_power_anker"], t_start, t_end, separate_directions=True)
        ma_chg_wh, ma_dis_wh, _ = integrate_interval_power(raw_entity_points["bat_power_marstek"], t_start, t_end, separate_directions=True)
        bat_total_chg = round(qc_chg_wh + an_chg_wh + ma_chg_wh, 2)
        bat_total_dis = round(qc_dis_wh + an_dis_wh + ma_dis_wh, 2)
        
        # 5. House load (both reported sensor and energy-balance calculated)
        house_wh, house_peak_w = integrate_interval_power(raw_entity_points["house_load"], t_start, t_end)
        house_calc_wh = round(max(0.0, grid_import_wh - grid_export_wh + pv_total_wh + bat_total_dis - bat_total_chg), 2)
        house_avg_w = round((house_wh if house_wh > 0 else house_calc_wh) * (60.0 / args.interval_min), 1)
        
        # 6. Battery SOC at interval end
        soc_qc = get_end_of_interval_state(raw_entity_points["soc_qcells"], t_end)
        soc_an = get_end_of_interval_state(raw_entity_points["soc_anker"], t_end)
        soc_ma = get_end_of_interval_state(raw_entity_points["soc_marstek"], t_end)
        
        # 7. EV Chargers
        soul_wh, _ = integrate_interval_power(raw_entity_points["ev_soul"], t_start, t_end)
        niro_wh, _ = integrate_interval_power(raw_entity_points["ev_niro"], t_start, t_end)
        ev_total_wh = round(soul_wh + niro_wh, 2)
        soul_cost = round((soul_wh / 1000.0) * price_float, 4)
        niro_cost = round((niro_wh / 1000.0) * price_float, 4)
        
        row = {
            "timestamp_start_local": t_start.astimezone().strftime("%Y-%m-%d %H:%M:%S"),
            "timestamp_end_local": t_end.astimezone().strftime("%Y-%m-%d %H:%M:%S"),
            "duration_min": args.interval_min,
            "grid_import_wh": grid_import_wh,
            "grid_export_wh": grid_export_wh,
            "grid_net_wh": grid_net_wh,
            "grid_power_avg_w": grid_power_avg_w,
            "electricity_price_eur_kwh": round(price_float, 4),
            "price_level": price_lvl,
            "interval_cost_eur": round(interval_cost, 4),
            "house_load_wh": house_wh,
            "house_load_calc_wh": house_calc_wh,
            "house_load_avg_w": house_avg_w,
            "house_load_peak_w": house_peak_w,
            "pv_qcells_wh": qcells_wh,
            "pv_anker_wh": anker_wh,
            "pv_marstek_wh": marstek_wh,
            "pv_total_wh": pv_total_wh,
            "pv_total_avg_w": pv_avg_w,
            "bat_qcells_charge_wh": qc_chg_wh,
            "bat_qcells_discharge_wh": qc_dis_wh,
            "bat_anker_charge_wh": an_chg_wh,
            "bat_anker_discharge_wh": an_dis_wh,
            "bat_marstek_charge_wh": ma_chg_wh,
            "bat_marstek_discharge_wh": ma_dis_wh,
            "bat_total_charge_wh": bat_total_chg,
            "bat_total_discharge_wh": bat_total_dis,
            "soc_qcells_end_pct": soc_qc,
            "soc_anker_end_pct": soc_an,
            "soc_marstek_end_pct": soc_ma,
            "ev_soul_wh": soul_wh,
            "ev_niro_wh": niro_wh,
            "ev_total_wh": ev_total_wh,
            "ev_soul_cost_eur": soul_cost,
            "ev_niro_cost_eur": niro_cost,
        }
        rows.append(row)
        
    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    with open(args.output, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
        
    print(f"\n[OK] Successfully saved {len(rows)} integrated {args.interval_min}-min Wh intervals to: {args.output}")

if __name__ == "__main__":
    main()
