from datetime import datetime
import hashlib
import hmac
import json
import os
import re
import shutil
import time
import unicodedata
import httpx

DOMAIN = "https://api.colnect.net"
APP_ID = 
APP_SECRET = 
USER_AGENT = "StampediaDashboard/1.0"

# 限額已刷新，可依當日可用額度調整單次執行請求數
MAX_REQUESTS_PER_RUN = 28
BATCH_SIZE = 20
DELAY_SEC = 0.5

# 本次目標年份
MIN_YEAR = 2021
MAX_YEAR = 2021

RAW_OUT = "stamps_raw.json"
CLEAN_OUT = "stamps_clean.json"
STATE_OUT = "fetch_state.json"
BACKUP_DIR = "backups"
STATE_MODE = "multi_country_2021_v1"

# 基礎核心國家
CORE_COUNTRY_IDS = [
            ("13", "Australia"),
            ("30", "Brazil"),
            ("38", "Canada"),
            ("74", "France"),
            ("97", "Hong Kong"),
            ("433", "India"),
            ("106", "Italy"),
            ("108", "Japan"),
            ("114", "Korea, South"),
            ("139", "Mexico"),
            ("151", "Netherlands"),
            ("192", "Singapore"),
            ("199", "Spain"),
            ("206", "Switzerland"),
]

CATEGORY_PRIORITY = [
    "People & History",
    "Nature & Ecology",
    "Geography & Landscapes",
    "Science & Technology",
    "Art & Culture",
    "Society & Daily Life",
    "Other & General",
]

BROAD_THEME_WEIGHTS = {
    "people": 0.6,
    "men": 0.6,
    "women": 0.6,
    "children": 0.7,
    "buildings": 0.7,
    "famous people": 0.8,
}

CONTEXT_BOOST_RULES = [
    (
        "Science & Technology",
        [
            r"\bspace\b", r"\brocket\b", r"\bsatellite\b", r"\bastronomy\b",
            r"\brailway\b", r"\btrain\b", r"\baviation\b", r"\baircraft\b",
            r"\bship\b", r"\bmedicine\b", r"\bvaccine\b", r"\bcomputer\b",
            r"\btelecom\b|\btelephone\b|\btelegraph\b",
        ],
    ),
    (
        "Geography & Landscapes",
        [
            r"\bharbour\b|\bharbor\b", r"\bisland\b", r"\bpeak\b|\bmountain\b",
            r"\bpark\b", r"\bcity\b|\btown\b|\bview\b", r"\bbridge\b",
            r"\blighthouse\b",
        ],
    ),
    (
        "Art & Culture",
        [
            r"\bolympic\b", r"\bsport\b|\bsports\b", r"\bmuseum\b",
            r"\bart\b|\bpainting\b", r"\bmusic\b|\bopera\b|\bdance\b",
        ],
    ),
    (
        "Nature & Ecology",
        [
            r"\bflower\b|\borchid\b|\btree\b", r"\bbird\b", r"\bfish\b",
            r"\bbutterfly\b", r"\bmammal\b|\bwildlife\b",
        ],
    ),
    (
        "Society & Daily Life",
        [
            r"\bfestival\b", r"\bnew year\b", r"\bpostal\b|\bstamp\b|\bphilatel\b",
            r"\bcharity\b|\bred cross\b", r"\buniversity\b|\bschool\b",
            r"\bcurrency\b|\bbank\b",
        ],
    ),
]


class QuotaExceededStop(Exception):
  pass


class EmptyOrInvalidJson(Exception):
  pass


def build_capi_hash(path_without_domain: str, timestamp: int, secret: str) -> str:
  payload = f"{path_without_domain}>|<{timestamp}".encode("utf-8")
  return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def make_caller(max_requests: int):
  used = {"count": 0}

  def call_colnect(endpoint_tail: str, lang: str = "en"):
    if used["count"] >= max_requests:
      raise QuotaExceededStop("已達單次請求上限")

    path_without_domain = f"/{lang}/api/{APP_ID}/{endpoint_tail.lstrip('/')}"
    timestamp = int(time.time())
    capi_hash = build_capi_hash(path_without_domain, timestamp, APP_SECRET)

    url = f"{DOMAIN}{path_without_domain}"
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Capi-Timestamp": str(timestamp),
        "Capi-Hash": capi_hash,
    }

    timeout = httpx.Timeout(connect=20.0, read=30.0, write=20.0, pool=20.0)
    with httpx.Client(http2=True, timeout=timeout) as client:
      resp = client.get(url, headers=headers)
      used["count"] += 1
      print(
          f"[{used['count']}/{max_requests}] HTTP {resp.status_code} -> "
          f"{endpoint_tail[:85]}"
      )
      resp.raise_for_status()
      text = resp.text.strip()
      if not text:
        raise EmptyOrInvalidJson("API 回傳空白內容")
      try:
        return json.loads(text)
      except json.JSONDecodeError as exc:
        raise EmptyOrInvalidJson(f"非 JSON 回應: {text[:80]!r}") from exc

  return call_colnect, used


def urlize(text: str) -> str:
  if not text:
    return ""
  s = unicodedata.normalize("NFKC", str(text))
  s = re.sub(r"&[^;]+;", "_", s)
  s = re.sub(r'[.\"><\\:/?#\[\]@!$&\'()*+,;=]', "", s)
  s = re.sub(r"[\s_]+", "_", s).strip("_")
  return s


def build_picture_url(pic_id, name: str, size: str = "t"):
  try:
    pid = int(pic_id)
  except (TypeError, ValueError):
    return None
  if pid <= 0:
    return None
  grouped = f"{pid:,}".replace(",", "/")
  slug = urlize(name)
  return f"https://i.colnect.net/images/{size}/{grouped}/{slug}.jpg"


def parse_year(issued_on):
  if not issued_on:
    return None
  m = re.search(r"\b(18\d\d|19\d\d|20\d\d)\b", str(issued_on))
  return int(m.group(1)) if m else None


def is_in_target_year_range(year_val) -> bool:
  return isinstance(year_val, int) and (MIN_YEAR <= year_val <= MAX_YEAR)


def parse_float(val):
  if val is None or val == "":
    return None
  try:
    return float(val)
  except (TypeError, ValueError):
    return None


def normalize_country_group(country_name: str) -> str:
  low = (country_name or "").strip().lower()
  if low == "china" or "people's republic" in low:
    return "China"
  if low.startswith("china "):
    return "China (Historical / Regional)"
  if "illegal" in low and ("united kingdom" in low or "great britain" in low):
    return "United Kingdom (Illegal / Unofficial)"
  if "united kingdom" in low or low == "great britain":
    return "United Kingdom"
  if "united states" in low:
    return "United States"
  if "korea, south" in low or "south korea" in low:
    return "South Korea"
  if low == "russian federation":
    return "Russia"
  return country_name or "Unknown"


def pick_primary_category_weighted(
    theme_names: list,
    macro_cats: list,
    name: str,
    series: str,
    description: str,
    category_map: dict,
    priority_list: list,
):
  if not macro_cats:
    return "Other & General", "low"

  name_to_cat = {}
  for info in category_map.values():
    if isinstance(info, dict) and "theme_name" in info:
      name_to_cat[info["theme_name"].lower()] = info.get(
          "macro_category", "Other & General"
      )

  scores = {cat: 0.0 for cat in priority_list}

  for tname in theme_names:
    low_t = str(tname).lower()
    cat = name_to_cat.get(low_t)
    if not cat:
      continue
    w = BROAD_THEME_WEIGHTS.get(low_t, 1.0)
    scores[cat] = scores.get(cat, 0.0) + w

  text_blob = f"{name} {series} {description}".lower()
  for cat, patterns in CONTEXT_BOOST_RULES:
    for pat in patterns:
      if re.search(pat, text_blob):
        scores[cat] = scores.get(cat, 0.0) + 0.75
        break

  priority_rank = {cat: idx for idx, cat in enumerate(priority_list)}
  best_cat = max(
      scores.keys(),
      key=lambda c: (scores[c], -priority_rank.get(c, 999)),
  )

  sorted_scores = sorted(scores.values(), reverse=True)
  top_score = sorted_scores[0]
  second_score = sorted_scores[1] if len(sorted_scores) > 1 else 0.0

  if top_score == 0:
    return "Other & General", "low"
  if top_score - second_score >= 1.0:
    conf = "high"
  elif top_score - second_score > 0:
    conf = "medium"
  else:
    conf = "tie"

  return best_cat, conf


def clean_item(raw_item: dict, category_map: dict) -> dict:
  tags_raw = str(raw_item.get("Tags") or "").strip()
  tag_ids = [t.strip() for t in tags_raw.split(",") if t.strip()]

  theme_names = []
  macro_list = []
  seen_macro = set()

  for tid in tag_ids:
    info = category_map.get(tid)
    if info:
      theme_names.append(info.get("theme_name", f"Tag#{tid}"))
      mcat = info.get("macro_category", "Other & General")
    else:
      theme_names.append(f"Tag#{tid}")
      mcat = "Other & General"

    if mcat not in seen_macro:
      seen_macro.add(mcat)
      macro_list.append(mcat)

  def clean_cat(key):
    v = raw_item.get(key)
    s = str(v).strip() if v is not None else ""
    return s if s else "Unknown"

  name = str(raw_item.get("Name") or "").strip()
  country = clean_cat("Country")
  series = clean_cat("Series")
  desc = str(raw_item.get("Description") or "").strip()

  primary_cat, confidence = pick_primary_category_weighted(
      theme_names, macro_list, name, series, desc, category_map, CATEGORY_PRIORITY
  )

  return {
      "item_id": str(raw_item.get("item_id") or ""),
      "name": name,
      "country": country,
      "country_group": normalize_country_group(country),
      "series": series,
      "issued_on": str(raw_item.get("Issued on") or "").strip(),
      "year": parse_year(raw_item.get("Issued on")),
      "currency": clean_cat("Currency"),
      "face_value_num": parse_float(raw_item.get("FaceValue")),
      "emission": clean_cat("Emission"),
      "printing": clean_cat("Printing"),
      "paper": clean_cat("Paper"),
      "format": clean_cat("Format"),
      "colors": clean_cat("Colors"),
      "tag_ids": tag_ids,
      "themes": theme_names,
      "macro_categories": macro_list,
      "primary_category": primary_cat,
      "category_confidence": confidence,
      "front_thumb_url": build_picture_url(
          raw_item.get("FrontPicture"), name, "t"
      ),
      "description": desc,
  }


def resolve_previously_fetched_countries(
    all_countries: list, raw_items: list, clean_items: list
) -> list:
  """從既有 raw/clean 數據找出先前抓取過的國家，並確保中、英、美正規主體包含在內"""
  seen_country_names = set()
  for item in raw_items + clean_items:
    if isinstance(item, dict):
      cname = str(item.get("country") or "").strip()
      if cname and cname.lower() != "unknown":
        seen_country_names.add(cname.lower())

  # 建立 stamps_countries.json 名稱對應表（排除明顯非法/Cinderella/Revenue 附屬項）
  exclude_tokens = ("illegal", "cinderella", "revenue stamps", "personalized")
  name_to_row = {}
  for row in all_countries:
    if not isinstance(row, list) or len(row) < 2:
      continue
    cid, cname = str(row[0]).strip(), str(row[1]).strip()
    low = cname.lower()
    if any(tok in low for tok in exclude_tokens):
      continue
    name_to_row[low] = (cid, cname)

  selected = []
  used_ids = set()

  # 1. 先加入核心中/英/美實體
  for cid, fallback_name in CORE_COUNTRY_IDS:
    matched_row = None
    for row in all_countries:
      if isinstance(row, list) and len(row) >= 2 and str(row[0]).strip() == cid:
        matched_row = (str(row[0]).strip(), str(row[1]).strip())
        break
    entry = matched_row or (cid, fallback_name)
    if entry[0] not in used_ids:
      selected.append(entry)
      used_ids.add(entry[0])

  # 2. 加入先前抓過的國家
  for low_cname in sorted(seen_country_names):
    if low_cname in name_to_row:
      cid, cname = name_to_row[low_cname]
      if cid not in used_ids:
        selected.append((cid, cname))
        used_ids.add(cid)

  return selected


def load_json_list(path: str):
  if not os.path.exists(path):
    return []
  try:
    with open(path, "r", encoding="utf-8") as f:
      data = json.load(f)
      return data if isinstance(data, list) else []
  except json.JSONDecodeError as e:
    print(f"[警告] {path} 無法完整解析: {e}")
    return []


def load_state(path: str):
  default_state = {
      "mode": STATE_MODE,
      "current_year": MAX_YEAR,
      "country_cursor": 0,
      "cached_ids": {},
      "queried_ids": [],
      "done_keys": {},
  }
  try:
    with open(path, "r", encoding="utf-8") as f:
      st = json.load(f)
      if st.get("mode") != STATE_MODE:
        return default_state
      for k, v in default_state.items():
        st.setdefault(k, v)
      return st
  except FileNotFoundError:
    return default_state


def backup_existing_files(did_backup: bool) -> bool:
  if did_backup:
    return True
  os.makedirs(BACKUP_DIR, exist_ok=True)
  stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
  for path in (RAW_OUT, CLEAN_OUT, STATE_OUT):
    if os.path.exists(path) and os.path.getsize(path) > 0:
      base = os.path.basename(path)
      name, ext = os.path.splitext(base)
      shutil.copy2(path, os.path.join(BACKUP_DIR, f"{name}_{stamp}{ext}"))
  return True


def save_all(raw_items, clean_items, state, did_backup: bool) -> bool:
  did_backup = backup_existing_files(did_backup)

  dedup_raw = {}
  for r in raw_items:
    if isinstance(r, dict):
      iid = str(r.get("item_id") or "")
      if iid:
        dedup_raw[iid] = r

  dedup_clean = {}
  for c in clean_items:
    if isinstance(c, dict):
      iid = str(c.get("item_id") or "")
      if iid:
        dedup_clean[iid] = c

  with open(RAW_OUT, "w", encoding="utf-8") as f:
    json.dump(list(dedup_raw.values()), f, ensure_ascii=False, indent=2)
  with open(CLEAN_OUT, "w", encoding="utf-8") as f:
    json.dump(list(dedup_clean.values()), f, ensure_ascii=False, indent=2)
  with open(STATE_OUT, "w", encoding="utf-8") as f:
    json.dump(state, f, ensure_ascii=False, indent=2)

  return did_backup


if __name__ == "__main__":
  with open("stamps_countries.json", "r", encoding="utf-8") as f:
    raw_countries = json.load(f)
  with open("stamps_field_titles.json", "r", encoding="utf-8") as f:
    field_titles = json.load(f)
  with open("theme_category_map.json", "r", encoding="utf-8") as f:
    category_map = json.load(f)

  # 保留所有既有 raw 與 clean 資料，不覆蓋既有內容
  raw_items = load_json_list(RAW_OUT)
  clean_items = load_json_list(CLEAN_OUT)

  clean_by_id = {
      str(x.get("item_id")): x
      for x in clean_items
      if isinstance(x, dict) and x.get("item_id")
  }
  for r in raw_items:
    if isinstance(r, dict):
      c_item = clean_item(r, category_map)
      if c_item["item_id"]:
        clean_by_id[c_item["item_id"]] = c_item
  clean_items = list(clean_by_id.values())

  target_countries = resolve_previously_fetched_countries(
      raw_countries, raw_items, clean_items
  )
  print(
      f"本輪多國廣度抓取（{MIN_YEAR}–{MAX_YEAR}），共 {len(target_countries)} 個國家/地區:",
      [f"{name}({cid})" for cid, name in target_countries],
  )

  state = load_state(STATE_OUT)
  seen_ids = {
      str(x.get("item_id"))
      for x in raw_items
      if isinstance(x, dict) and x.get("item_id")
  }
  queried_set = {str(x) for x in state.get("queried_ids", []) if x}
  blocked_ids = seen_ids | queried_set

  did_backup = backup_existing_files(False)

  call_colnect, used = make_caller(MAX_REQUESTS_PER_RUN)
  newly_added_raw = 0
  newly_added_clean_in_range = 0
  newly_fetched_countries = set()

  try:
    while state["current_year"] >= MIN_YEAR:
      yr = state["current_year"]

      for idx_c in range(state["country_cursor"], len(target_countries)):
        state["country_cursor"] = idx_c
        cid, cname = target_countries[idx_c]
        key = f"{cid}_{yr}"

        if state["done_keys"].get(key):
          continue

        print(f"\n--- [{yr} 年] {cname} (ID: {cid}) ---")

        if key not in state["cached_ids"]:
          try:
            list_data = call_colnect(
                f"list/cat/stamps/country/{cid}/year/{yr}", lang="en"
            )
          except EmptyOrInvalidJson as e:
            print(f"[跳過/完成] {cname} {yr} 清單無效或空: {e}")
            state["done_keys"][key] = True
            did_backup = save_all(raw_items, clean_items, state, did_backup)
            continue

          time.sleep(DELAY_SEC)

          if not isinstance(list_data, list) or not list_data:
            state["done_keys"][key] = True
            did_backup = save_all(raw_items, clean_items, state, did_backup)
            continue

          ids_for_year = [
              str(row[0])
              for row in list_data
              if isinstance(row, list) and len(row) > 0
          ]
          ids_for_year.sort(
              key=lambda x: int(x) if x.isdigit() else 0, reverse=True
          )
          state["cached_ids"][key] = [
              i for i in ids_for_year if i not in blocked_ids
          ]
          did_backup = save_all(raw_items, clean_items, state, did_backup)

        pending = [
            i for i in state["cached_ids"].get(key, []) if i not in blocked_ids
        ]

        if not pending:
          state["done_keys"][key] = True
          state["cached_ids"].pop(key, None)
          did_backup = save_all(raw_items, clean_items, state, did_backup)
          continue

        chunk = pending[:BATCH_SIZE]
        chunk_set = set(chunk)

        # 只要請求過就標記已請求並移出 cached_ids，避免重複消耗配額
        for item_id in chunk:
          queried_set.add(item_id)
          blocked_ids.add(item_id)
        state["queried_ids"] = sorted(queried_set)
        state["cached_ids"][key] = [
            i for i in state["cached_ids"].get(key, []) if i not in chunk_set
        ]

        ids_param = ",".join(chunk)
        try:
          items_raw = call_colnect(f"item/cat/stamps/id/{ids_param}", lang="en")
        except EmptyOrInvalidJson as e:
          print(f"[跳過批次] {cname} {yr} 回傳無效 JSON: {e}")
          if not state["cached_ids"].get(key):
            state["done_keys"][key] = True
            state["cached_ids"].pop(key, None)
          did_backup = save_all(raw_items, clean_items, state, did_backup)
          continue

        time.sleep(DELAY_SEC)

        if isinstance(items_raw, list):
          for r in items_raw:
            if isinstance(r, list):
              mapped = dict(zip(field_titles, r))
              item_id = str(r[0]) if len(r) > 0 else ""
              mapped["item_id"] = item_id
              if item_id and item_id not in seen_ids:
                seen_ids.add(item_id)
                blocked_ids.add(item_id)
                raw_items.append(mapped)
                newly_added_raw += 1

                c_item = clean_item(mapped, category_map)
                clean_by_id[item_id] = c_item
                clean_items = list(clean_by_id.values())
                if is_in_target_year_range(c_item["year"]):
                  newly_added_clean_in_range += 1
                  newly_fetched_countries.add(c_item["country_group"])

        if not state["cached_ids"].get(key):
          state["done_keys"][key] = True
          state["cached_ids"].pop(key, None)

        did_backup = save_all(raw_items, clean_items, state, did_backup)

      still_pending_this_year = any(
          not state["done_keys"].get(f"{cid}_{yr}")
          for cid, _ in target_countries
      )
      state["country_cursor"] = 0
      if not still_pending_this_year:
        state["current_year"] -= 1
      did_backup = save_all(raw_items, clean_items, state, did_backup)

  except QuotaExceededStop as e:
    print(f"\n[暫停] {e}，已安全存檔，下次執行會從目前進度接續。")
  except Exception as e:
    print(f"\n[發生錯誤] {type(e).__name__}: {e}，已保存目前進度。")

  did_backup = save_all(raw_items, clean_items, state, did_backup)
  in_range_count = sum(
      1 for x in clean_items if is_in_target_year_range(x.get("year"))
  )
  print(
      f"\n本次發送請求: {used['count']} 次 | Raw 新增: {newly_added_raw} 筆 | "
      f"Clean 總筆數: {len(clean_items)}（其中 {MIN_YEAR}–{MAX_YEAR} 年共 {in_range_count} 筆，本輪新增 {newly_added_clean_in_range} 筆）| "
      f"本輪新增覆蓋地區: {sorted(newly_fetched_countries)}"
  )