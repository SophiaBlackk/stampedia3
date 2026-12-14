from datetime import datetime
import json
import os
import shutil

from batch_fetch_stamps import (
    CATEGORY_PRIORITY,
    build_picture_url,
    clean_item,
    normalize_country_group,
    parse_float,
    parse_year,
    pick_primary_category_weighted,
)

RAW_PATH = "stamps_raw.json"
MAP_PATH = "theme_category_map.json"
CLEAN_PATH = "stamps_clean.json"
BACKUP_DIR = "backups"


def backup_existing_clean(clean_path: str, backup_dir: str) -> None:
  if not os.path.exists(clean_path):
    return
  os.makedirs(backup_dir, exist_ok=True)
  stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
  base_name = os.path.basename(clean_path)
  backup_file = os.path.join(backup_dir, f"{stamp}_{base_name}")
  shutil.copy2(clean_path, backup_file)
  print(f"已備份既有檔案至: {backup_file}")


def main() -> None:
  with open(RAW_PATH, "r", encoding="utf-8") as f:
    raw_items = json.load(f)

  with open(MAP_PATH, "r", encoding="utf-8") as f:
    category_map = json.load(f)

  if not isinstance(raw_items, list):
    raise ValueError(
        f"{RAW_PATH} 預期為 list，實際取得 {type(raw_items).__name__}"
    )

  backup_existing_clean(CLEAN_PATH, BACKUP_DIR)

  cleaned_items = []
  skipped = 0
  for item in raw_items:
    if not isinstance(item, dict):
      skipped += 1
      continue
    cleaned_items.append(clean_item(item, category_map))

  with open(CLEAN_PATH, "w", encoding="utf-8") as f:
    json.dump(cleaned_items, f, ensure_ascii=False, indent=2)

  print(f"重洗完成！共輸出 {len(cleaned_items)} 筆資料至 {CLEAN_PATH}")
  if skipped:
    print(f"跳過非 dict 項目: {skipped} 筆")


if __name__ == "__main__":
  main()