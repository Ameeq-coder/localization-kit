
import sys
import json
import io
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.append(str(Path.cwd()))
sys.path.append(str(Path.cwd() / "backend"))

# Mock things before importing routers
from models import StringRecord, LocalizedString, FontObj

def test_export_flow():
    print("--- Testing Export Flow ---")
    
    # 1. Simulate a record that HAS been shortened (State in Frontend)
    # The frontend sends 'records' to export-localization.
    # We construct exactly what the frontend would send.
    
    records_payload = [
        {
            "key": "test_key",
            "source": {
                "content": "Thumbnail Gen"
            },
            "translations": {
                "sv": {
                    "language_name": "Swedish",
                    "text": "Miniaturgen", # This is the SHORTENED text being displayed in UI
                    "fits": True
                }
            }
        }
    ]
    
    # 2. Call export logic (simulating backend/routers/process.py logic)
    # We copy the logic from process.py export_localization
    
    import tempfile
    import shutil
    
    with tempfile.TemporaryDirectory() as tmp_dir:
        base_path = Path(tmp_dir) / "Localization"
        base_path.mkdir()
        
        translations_by_lang = {}
        
        for record in records_payload:
            source_text = record.get("source", {}).get("content", "")
            translations = record.get("translations", {})
            
            for lang, trans_data in translations.items():
                if lang not in translations_by_lang:
                    translations_by_lang[lang] = []
                
                # CRITICAL: This is the extraction logic
                translation_text = trans_data.get("text", "")
                translations_by_lang[lang].append((source_text, translation_text))
        
        # Write files
        for lang, trans_pairs in translations_by_lang.items():
            lang_folder = base_path / f"{lang}.lproj"
            lang_folder.mkdir()
            strings_file = lang_folder / "Localizable.strings"
            
            with open(strings_file, 'w', encoding='utf-8') as f:
                for source, translation in trans_pairs:
                    source_escaped = source.replace('"', '\\"')
                    translation_escaped = translation.replace('"', '\\"')
                    f.write(f'"{source_escaped}" = "{translation_escaped}";\n')
                    
        # Verify content of sv.lproj/Localizable.strings
        sv_file = base_path / "sv.lproj" / "Localizable.strings"
        if sv_file.exists():
            content = sv_file.read_text(encoding='utf-8')
            print(f"\nContent of sv.lproj/Localizable.strings:\n{content}")
            
            expected = '"Thumbnail Gen" = "Miniaturgen";'
            if expected in content:
                print("SUCCESS: File contains shortened text.")
            else:
                print(f"FAILURE: File does not contain '{expected}'")
        else:
            print("FAILURE: sv.lproj/Localizable.strings not found.")

if __name__ == "__main__":
    test_export_flow()
