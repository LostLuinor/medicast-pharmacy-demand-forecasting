"""
==============================================================================
RAW DATASET GENERATOR
==============================================================================
Indonesian Retail Pharmacy Dataset - Raw Version

Purpose:
    Generate the "Raw" version of the Sales and Stock datasets from the original
    Excel exports of the pharmacy POS system. The Raw version preserves the
    original values and structure as much as possible, with ONLY the
    following modifications:
      1. Removal of report header rows (titles, period labels) that are not data
      2. Anonymization of personally identifiable information (PII), required
         by ethics guidelines and Indonesian data protection regulations.
         This covers the name columns of the Sales export AND the patient names
         that the POS writes into the free-text Keterangan (TransactionDescription)
         column of the Stock export (e.g. "...,Pasien :<name>"); both use the
         same Patient_xxx codes.
         Supplier names in the Stock purchase / purchase-return descriptions
         ("Pembelian Dari <supplier> dengan ...") are also replaced by
         Supplier_xxx codes, so the suppliers cannot point to the pharmacy's
         location. The suppliers' own invoice numbers on purchase, purchase-
         return and deleted-purchase rows (DocumentNumber and the "no faktur"
         text) are replaced by stable PINV_xxxxxx codes, because staff often
         typed supplier names or branch/place codes into them.
      3. Translation of column headers from Indonesian to English (values
         themselves are left as-is; only the column names are translated)
      4. Private value replacements: a short private list (kept next to the
         Excel exports, never published) generalizes the few values that would
         otherwise reveal the pharmacy's location. The script stops if the list
         is missing, unless --no-replacements is given.

Output:
    - sales_raw.csv     : Raw sales transaction data
    - stock_raw.csv     : Raw stock movement data
    - _PRIVATE_anonymization_map.csv : Mapping of original names to anonymized IDs
                                       (kept private, NOT to be published). Written
                                       next to the Stock Excel export (or to
                                       --map-dir), never inside raw_dataset/.

Usage:
    The original Excel exports are NOT part of the published dataset (they
    contain personal information), so they must be supplied by whoever runs
    this script. Keep them OUTSIDE the dataset folder, together with the
    private value-replacement list, so they can never be zipped by accident:

        <parent folder>/
        ├── POS Export/                          (private, never published)
        │   ├── Sales 2023-2025.xlsx
        │   ├── Stock 2023-2025.xlsx
        │   └── _PRIVATE_value_replacements.csv  (columns: table, column,
        │                                         original, replacement)
        └── <dataset root>/
            ├── raw_dataset/                     (output: created automatically)
            └── processing script/               (this file)

    Point to each Excel file with its own option (--sales / --stock are short
    forms of --sales-input / --stock-input):
        python generate_raw.py --root "path/to/dataset" --sales "path/to/POS Export/Sales 2023-2025.xlsx" --stock "path/to/POS Export/Stock 2023-2025.xlsx"

    The private value-replacement list is read from the folder that holds the
    Stock export (or from --map-dir); the private anonymization map is written
    to the same folder. To run without replacements, add --no-replacements.
==============================================================================
"""

import argparse
import os
import re
import sys

import pandas as pd

# ----------------------------------------------------------------------------
# CONFIGURATION
# ----------------------------------------------------------------------------
# Default dataset root = the folder that contains "processing script/"
# (the parent of this script's folder).
DEFAULT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SALES_FILENAME = 'Sales 2023-2025.xlsx'
STOCK_FILENAME = 'Stock 2023-2025.xlsx'

# Filled in by configure_paths() (called once at import and again from main()).
SALES_INPUT = STOCK_INPUT = OUTPUT_DIR = None


def _resolve_input(explicit_path, filename, root):
    """Use the explicit path if given; otherwise look in the dataset root,
    then in the current working directory (the pre-existing behaviour)."""
    if explicit_path:
        return os.path.abspath(explicit_path)
    for folder in (root, os.getcwd()):
        candidate = os.path.join(folder, filename)
        if os.path.isfile(candidate):
            return candidate
    return os.path.join(root, filename)   # reported as missing by main()


def configure_paths(root, sales_input=None, stock_input=None):
    """Point all input/output paths at the given dataset root folder."""
    global SALES_INPUT, STOCK_INPUT, OUTPUT_DIR
    root = os.path.abspath(root)

    # Input file paths (the original Excel files from the pharmacy)
    SALES_INPUT = _resolve_input(sales_input, SALES_FILENAME, root)
    STOCK_INPUT = _resolve_input(stock_input, STOCK_FILENAME, root)

    # Output directory for the raw CSV files
    OUTPUT_DIR = os.path.join(root, 'raw_dataset')


configure_paths(DEFAULT_ROOT)


# ----------------------------------------------------------------------------
# ANONYMIZATION HELPERS
# ----------------------------------------------------------------------------
def build_anonymization_map(values, prefix):
    """
    Build a deterministic mapping from real names to anonymized IDs.
    Uses sorted unique values so the mapping is reproducible across runs.

    Args:
        values: pandas Series containing the names to anonymize
        prefix: string prefix for the anonymized ID (e.g., 'Cashier', 'Patient')

    Returns:
        dict mapping {original_name: anonymized_id}
    """
    # Drop nulls and get unique sorted names
    unique_names = sorted(values.dropna().astype(str).unique())
    # Build the map with zero-padded IDs (e.g., Cashier_001, Cashier_002, ...)
    return {name: f"{prefix}_{i+1:03d}" for i, name in enumerate(unique_names)}


def apply_anonymization(series, mapping):
    """
    Replace values in a pandas Series using the provided mapping.
    Preserves NaN/null values (they stay NaN, not converted).

    Args:
        series: pandas Series to anonymize
        mapping: dict {original: anonymized}

    Returns:
        pandas Series with anonymized values
    """
    return series.map(mapping).fillna(series)


# The POS writes the customer into the stock-card description of a sale, e.g.
#   "Penjualan dengan No Faktur :PJ2405160065,Pasien :<name>"
PATIENT_IN_DESCRIPTION = re.compile(r'(?i)(pasien\s*:\s*)([^\r\n]*)')


def _normalize_name(name):
    """Case-, spacing- and whitespace-insensitive key for matching names
    (the same person can be typed 'NAME', 'Name ' or 'name')."""
    return re.sub(r'\s+', ' ', str(name)).strip().casefold()


def anonymize_stock_descriptions(descriptions, patient_map):
    """
    Replace patient names inside the Stock TransactionDescription column with
    the anonymized patient IDs used in the Sales file.

    Names are matched to the Sales patient map ignoring case/spacing. A name
    that never appears in Sales gets the next free ID (Patient_013, ...), so
    no real name is ever left in the output.

    Args:
        descriptions: pandas Series with the original descriptions
        patient_map:  dict {original_name: 'Patient_xxx'} built from Sales

    Returns:
        (anonymized Series, dict {name as typed in Stock: anonymized ID})
    """
    lookup = {_normalize_name(name): pid for name, pid in patient_map.items()}
    typed = descriptions.astype('string').str.extract(PATIENT_IN_DESCRIPTION)[1].str.strip()
    typed = typed[typed.notna() & (typed != '')]

    # Names that never occur in Sales receive new IDs, in a reproducible order
    new_keys = sorted({_normalize_name(n) for n in typed.unique()} - set(lookup))
    next_id = len(patient_map) + 1
    for key in new_keys:
        lookup[key] = f"Patient_{next_id:03d}"
        next_id += 1

    stock_map = {name: lookup[_normalize_name(name)] for name in sorted(typed.unique())}

    def _replace(match):
        name = match.group(2).strip()
        if not name:
            return match.group(0)
        return match.group(1) + lookup[_normalize_name(name)]

    anonymized = descriptions.astype('string').str.replace(PATIENT_IN_DESCRIPTION, _replace, regex=True)
    # Keep original missing values missing and the original object dtype
    anonymized = anonymized.astype(object).where(descriptions.notna(), descriptions)

    # Safety check: no typed name may survive in the output
    leftover = anonymized.astype('string').str.extract(PATIENT_IN_DESCRIPTION)[1].str.strip()
    leftover = leftover[leftover.notna() & (leftover != '')]
    assert leftover.str.match(r'^Patient_\d{3}$').all(), "Un-anonymized patient name left in stock descriptions!"

    print(f"      Anonymized {len(typed):,} stock rows containing a patient name "
          f"({len(stock_map)} distinct spellings; "
          f"{len(new_keys)} person(s) not present in the Sales file got new IDs)")
    return anonymized, stock_map


# Supplier names appear in purchase and purchase-return descriptions, e.g.
#   "Pembelian Dari <supplier> dengan no faktur : 123"
#   "Retur Pembelian Obat Dari <supplier> dengan no faktur : 123"
SUPPLIER_IN_DESCRIPTION = re.compile(r'(?i)(\bdari\s+)(.+?)(\s+dengan\b)')


def anonymize_supplier_names(descriptions):
    """
    Replace supplier names in the Stock TransactionDescription column with
    deterministic Supplier_xxx codes (sorted names -> Supplier_001, ...).

    Args:
        descriptions: pandas Series with the descriptions

    Returns:
        (anonymized Series, dict {supplier name: 'Supplier_xxx'})
    """
    text = descriptions.astype('string')
    names = text.str.extract(SUPPLIER_IN_DESCRIPTION)[1].str.strip()
    supplier_map = build_anonymization_map(names[names.notna() & (names != '')], 'Supplier')

    def _replace(match):
        name = match.group(2).strip()
        return match.group(1) + supplier_map.get(name, name) + match.group(3)

    anonymized = text.str.replace(SUPPLIER_IN_DESCRIPTION, _replace, regex=True)
    anonymized = anonymized.astype(object).where(descriptions.notna(), descriptions)

    # Safety check: every supplier position must now hold a Supplier_xxx code
    left = anonymized.astype('string').str.extract(SUPPLIER_IN_DESCRIPTION)[1].dropna().str.strip()
    assert left.str.match(r'^Supplier_\d{3}$').all(), "Un-anonymized supplier name left in stock descriptions!"

    print(f"      Replaced supplier names in {int(names.notna().sum()):,} stock rows "
          f"({len(supplier_map)} distinct suppliers)")
    return anonymized, supplier_map


# Rows that carry a supplier's invoice number (DocumentNumber == "no faktur" text):
#   "Pembelian Dari <supplier> dengan no faktur : <invoice>"
#   "Retur Pembelian Obat Dari <supplier> dengan no faktur : <invoice>"
#   "Pembelian dengan no. faktur: <invoice> telah di hapus"   (deleted purchase)
PURCHASE_ROW = re.compile(r'(?i)^\s*(?:pembelian dari|retur pembelian)|telah di ?hapus')
INVOICE_IN_DESCRIPTION = re.compile(r'(?i)(faktur\s*:\s*)(.*?)(\s+telah di ?hapus)?(\s*)$')


def anonymize_purchase_invoices(df):
    """
    Replace supplier invoice numbers on purchase, purchase-return and
    deleted-purchase rows with stable PINV_xxxxxx codes, in both DocumentNumber
    and the "no faktur" part of TransactionDescription. The same invoice always
    gets the same code (numbered in order of first appearance), so rows of one
    delivery still group together and returns/deletions still match the
    purchase they refer to. Sales, transfers and stock-take documents are not
    touched.

    Args:
        df: Stock DataFrame with DocumentNumber and TransactionDescription

    Returns:
        (DataFrame, dict {original invoice number: 'PINV_xxxxxx'})
    """
    desc = df['TransactionDescription'].astype('string')
    is_purchase = desc.str.contains(PURCHASE_ROW, na=False)
    docs = df.loc[is_purchase, 'DocumentNumber'].astype(str).str.strip()
    invoice_map = {inv: f"PINV_{i+1:06d}" for i, inv in enumerate(pd.unique(docs))}

    df.loc[is_purchase, 'DocumentNumber'] = docs.map(invoice_map)

    def _replace(match):
        inv = match.group(2).strip()
        return match.group(1) + invoice_map.get(inv, inv) + (match.group(3) or '') + match.group(4)

    df.loc[is_purchase, 'TransactionDescription'] = (
        desc[is_purchase].str.replace(INVOICE_IN_DESCRIPTION, _replace, regex=True).astype(object)
    )

    # Safety checks: every purchase row now carries a code, and its description
    # quotes the same code as its DocumentNumber.
    new_docs = df.loc[is_purchase, 'DocumentNumber']
    assert new_docs.str.match(r'^PINV_\d{6}$').all(), "Un-coded purchase DocumentNumber left!"
    quoted = df.loc[is_purchase, 'TransactionDescription'].str.extract(INVOICE_IN_DESCRIPTION)[1].str.strip()
    assert (quoted == new_docs).all(), "Invoice number in description does not match DocumentNumber!"

    print(f"      Replaced invoice numbers on {int(is_purchase.sum()):,} purchase rows "
          f"({len(invoice_map):,} distinct invoices)")
    return df, invoice_map


def anonymize_shift_column(shift_value, cashier_map):
    """
    The Shift column has format 'YYYYMMDD-SHIFT-cashiername'
    (e.g., '20230102-PAGI-<cashier name>').
    We anonymize ONLY the cashier name portion to keep the date and shift
    period intact, since those are not personally identifying.

    Args:
        shift_value: string like '20230102-PAGI-<cashier name>' or NaN
        cashier_map: dict mapping cashier names to anonymized IDs

    Returns:
        Anonymized shift string, e.g. '20230102-PAGI-Cashier_001'
    """
    if pd.isna(shift_value):
        return shift_value
    # Split into 3 parts: date, period, cashier name
    parts = str(shift_value).rsplit('-', 1)
    if len(parts) == 2:
        date_period, cashier_name = parts
        anon_cashier = cashier_map.get(cashier_name, cashier_name)
        return f"{date_period}-{anon_cashier}"
    return shift_value


# ----------------------------------------------------------------------------
# PRIVATE VALUE REPLACEMENTS
# ----------------------------------------------------------------------------
REPLACEMENTS_FILENAME = '_PRIVATE_value_replacements.csv'
REPLACEMENT_COLUMNS = ['table', 'column', 'original', 'replacement']


def load_value_replacements(map_dir, no_replacements=False):
    """
    Read the private value-replacement list from map_dir. Each row replaces a
    whole cell value exactly: table ('sales' or 'stock'), column, original,
    replacement. The list is kept with the Excel exports and never published.

    Stops with an error if the list is missing (so location-revealing values
    cannot slip back in unnoticed), unless no_replacements is True.
    """
    path = os.path.join(map_dir, REPLACEMENTS_FILENAME)
    if not os.path.isfile(path):
        if no_replacements:
            print("      No private value replacements applied (--no-replacements).")
            return pd.DataFrame(columns=REPLACEMENT_COLUMNS)
        sys.exit(f"ERROR: private value-replacement list not found:\n  {path}\n"
                 "Put it next to the Stock Excel export (or pass --map-dir), "
                 "or run with --no-replacements.")
    rules = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in REPLACEMENT_COLUMNS if c not in rules.columns]
    if missing:
        sys.exit(f"ERROR: {path} is missing column(s): {missing}")
    rules['table'] = rules['table'].str.strip().str.lower()
    if not rules['table'].isin(['sales', 'stock']).all():
        sys.exit(f"ERROR: in {path}, 'table' must be 'sales' or 'stock'.")
    print(f"      Loaded {len(rules)} private value replacement(s) from {path}")
    return rules


def apply_value_replacements(df, rules, table):
    """
    Apply the private replacements for one table. Only cells whose whole value
    (ignoring surrounding spaces) equals 'original' are changed. A rule that
    matches no cell stops the script, so a typo cannot silently do nothing.

    Returns:
        (DataFrame, dict {original: replacement}) -- the dict goes into the
        private anonymization map
    """
    applied = {}
    for r in rules[rules['table'] == table].itertuples(index=False):
        if r.column not in df.columns:
            sys.exit(f"ERROR: value replacement refers to unknown {table} column '{r.column}'.")
        hit = (df[r.column].astype('string').str.strip() == r.original.strip()).fillna(False)
        n = int(hit.sum())
        if n == 0:
            sys.exit(f"ERROR: a value replacement for {table}.{r.column} matched no cells "
                     f"(check {REPLACEMENTS_FILENAME} for typos).")
        df.loc[hit, r.column] = r.replacement
        applied[f"{table}.{r.column}: {r.original}"] = r.replacement
        print(f"      {table}.{r.column}: '{r.original}' -> '{r.replacement}' ({n:,} cells)")
    if not applied:
        print(f"      No private value replacements for the {table} table.")
    return df, applied


# ----------------------------------------------------------------------------
# SALES DATASET PROCESSING
# ----------------------------------------------------------------------------
def process_sales_raw(value_rules):
    """
    Read the original Sales Excel, remove junk header rows, anonymize PII,
    and save as CSV. All 35 original columns are preserved.
    """
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    print("\n" + "="*70)
    print("PROCESSING SALES DATASET (RAW)")
    print("="*70)

    # Step 1: Read the Excel file, skipping the first 3 rows
    # The first 3 rows are the pharmacy name, report title and period label (not data),
    # so the actual column headers are on row 4 (index 3).
    print("[1/7] Loading Sales Excel file...")
    df = pd.read_excel(SALES_INPUT, skiprows=3)
    print(f"      Loaded {len(df):,} rows x {len(df.columns)} columns")

    # Step 2: Build anonymization maps for each PII column
    # We anonymize: Kasir (cashier), Nama Pasien (patient name),
    # Nama Dokter (doctor name), Sales (salesperson)
    print("[2/7] Building anonymization maps...")
    cashier_map = build_anonymization_map(df['Kasir'], 'Cashier')
    patient_map = build_anonymization_map(df['Nama Pasien'], 'Patient')
    doctor_map = build_anonymization_map(df['Nama Dokter'], 'Doctor')
    sales_map = build_anonymization_map(df['Sales'], 'Salesperson')

    print(f"      Found {len(cashier_map)} unique cashiers")
    print(f"      Found {len(patient_map)} unique patients")
    print(f"      Found {len(doctor_map)} unique doctors")
    print(f"      Found {len(sales_map)} unique salespersons")

    # Step 3: Apply anonymization to the relevant columns
    print("[3/7] Applying anonymization...")
    df['Kasir'] = apply_anonymization(df['Kasir'], cashier_map)
    df['Nama Pasien'] = apply_anonymization(df['Nama Pasien'], patient_map)
    df['Nama Dokter'] = apply_anonymization(df['Nama Dokter'], doctor_map)
    df['Sales'] = apply_anonymization(df['Sales'], sales_map)

    # Step 4: Anonymize the Shift column
    # Shift contains the cashier name as a suffix (e.g., '20230102-PAGI-<cashier name>'),
    # so we need special handling to anonymize ONLY the name portion.
    print("[4/7] Anonymizing Shift column...")
    df['Shift'] = df['Shift'].apply(lambda x: anonymize_shift_column(x, cashier_map))

    # Step 5: Rename columns to English
    print("[5/7] Renaming columns to English...")
    df = df.rename(columns={
        'No'              : 'RowNumber',
        'Tanggal'         : 'DateTime',
        'Kasir'           : 'CashierID',
        'No. Faktur'      : 'InvoiceNumber',
        'Pabrik'          : 'Manufacturer',
        'Golongan'        : 'DrugClass',
        'Kategori'        : 'Category',
        'Kode Obat'       : 'DrugCode',
        'Nama Obat'       : 'DrugName',
        'No. Batch & ED'  : 'BatchAndExpiryDate',
        'No. Resep'       : 'PrescriptionNumber',
        'Nama Pasien'     : 'PatientID',
        'Nama Dokter'     : 'DoctorID',
        'Sales'           : 'SalespersonID',
        'Jumlah'          : 'Quantity',
        'Satuan'          : 'Unit',
        'Harga Jual'      : 'PriceTier',
        'Harga'           : 'UnitPrice',
        'Promo Penjualan' : 'SalesPromo',
        'Nama Promo'      : 'PromoName',
        'Diskon'          : 'DiscountPct',
        'Nominal Diskon'  : 'DiscountAmount',
        'Tuslah'          : 'ServiceFee',
        'Embalase'        : 'PackagingFee',
        'No. Faktur Pajak': 'TaxInvoiceNumber',
        'Subtotal'        : 'Subtotal',
        'Diskon Faktur'   : 'InvoiceDiscountPct',
        'Promo Member'    : 'IsMember',
        'Diskon Promo'    : 'PromoDiscountPct',
        'Pajak Faktur'    : 'TaxAmount',
        'Biaya'           : 'AdditionalFee',
        'Jenis'           : 'PaymentType',
        'Jumlah Cetak'    : 'PrintCount',
        'Total'           : 'TotalPrice',
    })

    # Step 6: Apply the private value replacements (location-revealing values)
    print("[6/7] Applying private value replacements...")
    df, sales_replacements = apply_value_replacements(df, value_rules, 'sales')

    # Step 7: Save the raw CSV file
    print("[7/7] Saving sales_raw.csv...")
    output_path = os.path.join(OUTPUT_DIR, 'sales_raw.csv')
    df.to_csv(output_path, index=False)
    file_size_mb = os.path.getsize(output_path) / (1024 * 1024)
    print(f"      Saved to {output_path} ({file_size_mb:.1f} MB)")

    # Return the anonymization maps so we can save them separately
    return {
        'cashiers': cashier_map,
        'patients': patient_map,
        'doctors': doctor_map,
        'salespersons': sales_map,
        'value_replacements_sales': sales_replacements,
    }


# ----------------------------------------------------------------------------
# STOCK DATASET PROCESSING
# ----------------------------------------------------------------------------
def process_stock_raw(patient_map, value_rules):
    """
    Read the original Stock Excel, remove junk header rows, anonymize the
    patient names the POS writes into the description column, and save as CSV.
    All 15 original columns are preserved.

    Args:
        patient_map: {original_name: 'Patient_xxx'} from process_sales_raw(), so
                     a patient has the same ID in both files.

    Returns:
        (dict {name as typed in Stock: anonymized ID},
         dict {supplier name: Supplier_xxx},
         dict {invoice number: PINV_xxxxxx})  -- all for the private map
    """
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    print("\n" + "="*70)
    print("PROCESSING STOCK DATASET (RAW)")
    print("="*70)

    # Step 1: Read the Excel file, skipping the first 3 rows
    # The first 3 rows are: pharmacy name, report title, period label.
    # The actual column headers are on row 4 (index 3).
    print("[1/7] Loading Stock Excel file...")
    df = pd.read_excel(STOCK_INPUT, skiprows=3)
    print(f"      Loaded {len(df):,} rows x {len(df.columns)} columns")

    # Step 2: Rename columns to English
    print("[2/7] Renaming columns to English...")
    df = df.rename(columns={
        'No.'       : 'RowNumber',
        'Tanggal'   : 'DateTime',
        'Gudang'    : 'Warehouse',
        'Kode Obat' : 'DrugCode',
        'Nama Obat' : 'DrugName',
        'No. Bukti' : 'DocumentNumber',
        'Keterangan': 'TransactionDescription',
        'Stok Awal' : 'InitialStock',
        'Masuk'     : 'StockIn',
        'Keluar'    : 'StockOut',
        'Sisa Stok' : 'RemainingStock',
        'Golongan'  : 'DrugClass',
        'Kategori'  : 'Category',
        'Jenis Obat': 'DrugType',
        'Status'    : 'Status',
    })

    # Step 3: Anonymize patient names in the free-text description
    # (all other columns of the Stock export contain no personal information)
    print("[3/7] Anonymizing patient names in TransactionDescription...")
    df['TransactionDescription'], stock_patient_map = anonymize_stock_descriptions(
        df['TransactionDescription'], patient_map
    )

    # Step 4: Replace supplier names in purchase / purchase-return descriptions
    print("[4/7] Replacing supplier names in TransactionDescription...")
    df['TransactionDescription'], supplier_map = anonymize_supplier_names(
        df['TransactionDescription']
    )

    # Step 5: Replace the suppliers' invoice numbers on purchase rows
    print("[5/7] Replacing purchase invoice numbers...")
    df, invoice_map = anonymize_purchase_invoices(df)

    # Step 6: Apply the private value replacements (location-revealing values)
    print("[6/7] Applying private value replacements...")
    df, stock_replacements = apply_value_replacements(df, value_rules, 'stock')

    # Step 7: Save the raw CSV file
    print("[7/7] Saving stock_raw.csv...")
    output_path = os.path.join(OUTPUT_DIR, 'stock_raw.csv')
    df.to_csv(output_path, index=False)
    file_size_mb = os.path.getsize(output_path) / (1024 * 1024)
    print(f"      Saved to {output_path} ({file_size_mb:.1f} MB)")
    return stock_patient_map, supplier_map, invoice_map, stock_replacements


# ----------------------------------------------------------------------------
# ANONYMIZATION MAP STORAGE
# ----------------------------------------------------------------------------
def save_anonymization_maps(maps, out_dir):
    """
    Save the anonymization mappings to a CSV file. This file is for INTERNAL
    USE ONLY and must NOT be published. It allows the research team to trace
    back anonymized IDs to original names if needed for verification.

    Args:
        maps: dict containing the anonymization maps (Sales name columns,
              the patient names found in the Stock descriptions, and suppliers)
        out_dir: folder to write the private map to (kept OUTSIDE the dataset)
    """
    print("\n" + "="*70)
    print("SAVING ANONYMIZATION MAPS (PRIVATE — DO NOT PUBLISH)")
    print("="*70)

    # Combine all maps into a single long-format dataframe
    rows = []
    for category, mapping in maps.items():
        for original, anonymized in mapping.items():
            rows.append({
                'category': category,
                'original_name': original,
                'anonymized_id': anonymized,
            })

    df_map = pd.DataFrame(rows)
    os.makedirs(out_dir, exist_ok=True)
    output_path = os.path.join(out_dir, '_PRIVATE_anonymization_map.csv')
    df_map.to_csv(output_path, index=False)
    print(f"Saved {len(df_map)} mappings to {output_path}")
    print("⚠️  WARNING: This file contains PII. Do NOT upload to public repository.")


# ----------------------------------------------------------------------------
# MAIN EXECUTION
# ----------------------------------------------------------------------------
def main(argv=None):
    """Run the complete raw dataset generation pipeline."""
    parser = argparse.ArgumentParser(
        description="Generate the Raw Sales and Stock CSV files from the original Excel exports."
    )
    parser.add_argument(
        '--root', default=DEFAULT_ROOT,
        help="Dataset root folder. raw_dataset/ is created inside it, and the Excel files "
             "are looked for in it. Default: the parent folder of this script's folder."
    )
    parser.add_argument('--sales-input', '--sales', dest='sales_input', default=None,
                        metavar='FILE',
                        help=f"Path to the sales Excel export ('{SALES_FILENAME}') if it is not "
                             f"inside --root.")
    parser.add_argument('--stock-input', '--stock', dest='stock_input', default=None,
                        metavar='FILE',
                        help=f"Path to the stock Excel export ('{STOCK_FILENAME}') if it is not "
                             f"inside --root.")
    parser.add_argument('--map-dir', dest='map_dir', default=None, metavar='FOLDER',
                        help="Folder for the private _PRIVATE_anonymization_map.csv. "
                             "Default: the folder that holds the Stock Excel export.")
    parser.add_argument('--no-replacements', dest='no_replacements', action='store_true',
                        help=f"Run without the private {REPLACEMENTS_FILENAME} (not recommended: "
                             "location-revealing values would stay in the output).")
    args = parser.parse_args(argv)
    configure_paths(args.root, args.sales_input, args.stock_input)
    # The private map must never land inside the dataset folder that gets published.
    def _inside(path, folder):
        try:
            return os.path.commonpath([os.path.abspath(path), os.path.abspath(folder)]) == os.path.abspath(folder)
        except ValueError:          # different drives on Windows
            return False
    map_dir = os.path.abspath(args.map_dir) if args.map_dir else os.path.dirname(STOCK_INPUT)
    if _inside(map_dir, args.root):
        if args.map_dir:
            sys.exit("ERROR: --map-dir must be outside the dataset folder (--root).")
        map_dir = os.path.dirname(os.path.abspath(args.root))   # e.g. Excel files inside root

    missing = [p for p in (SALES_INPUT, STOCK_INPUT) if not os.path.isfile(p)]
    if missing:
        sys.exit(
            "ERROR: Original Excel export(s) not found:\n  " + "\n  ".join(missing) +
            "\nPass their paths with --sales and --stock (keep them outside the dataset folder)."
        )
    value_rules = load_value_replacements(map_dir, args.no_replacements)

    print("\n" + "█"*70)
    print("█  INDONESIAN RETAIL PHARMACY DATASET — RAW GENERATOR")
    print("█"*70)
    print(f"Sales input : {SALES_INPUT}")
    print(f"Stock input : {STOCK_INPUT}")
    print(f"Output dir  : {OUTPUT_DIR}")

    # Process Sales (returns anonymization maps for PII)
    anonymization_maps = process_sales_raw(value_rules)

    # Process Stock (patient names in descriptions get the same IDs as in Sales)
    stock_patient_map, supplier_map, invoice_map, stock_replacements = process_stock_raw(
        anonymization_maps['patients'], value_rules)
    anonymization_maps['patients_as_typed_in_stock'] = stock_patient_map
    anonymization_maps['suppliers'] = supplier_map
    anonymization_maps['purchase_invoices'] = invoice_map
    anonymization_maps['value_replacements_stock'] = stock_replacements

    # Save the anonymization maps to a private file OUTSIDE the dataset folder
    save_anonymization_maps(anonymization_maps, map_dir)

    print("\n" + "="*70)
    print("✅ RAW DATASET GENERATION COMPLETE")
    print("="*70)
    print(f"Output directory: {OUTPUT_DIR}")
    print("Files generated:")
    for f in sorted(os.listdir(OUTPUT_DIR)):
        path = os.path.join(OUTPUT_DIR, f)
        size_mb = os.path.getsize(path) / (1024 * 1024)
        print(f"  - {f} ({size_mb:.1f} MB)")


if __name__ == '__main__':
    main()
