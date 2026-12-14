# Academy shop

[Company catalog contract](https://github.com/Fuzzy-Technologies/fuzzy-technologies.github.io/blob/a695e178e2f9d0170799df95d763581ded3406db/docs/STORE.md) · [Academy selection](../store.lock.json) · [Academy image map](../assets/shop-images.json)

The pinned company catalog is the only source of product data.
The Python build fetches the two public JSON files under `store/` from the exact
company commit in the lock. The adapter checks the independently trusted
Draft 7 schema digest, the catalog bytes and version, and the publication
rules. Each build needs access to raw.githubusercontent.com. Failed requests
stop the build after three attempts. There is no persistent catalog cache.

The output at `build/public/shop.json` keeps the Academy format and includes
the seller channel and original artwork links alongside the local filenames.
The browser reads that file and the local WebPs. It contacts an external
destination only when a reader follows a link. The shop owns its styles and
navigation. Course metadata still lives in `catalog.json`. The entitlement
store in `academy/store.py` has no shop responsibilities.

## Update

1. Obtain the full SHA of the reviewed, merged company change. Check the
   document version and the proposed sellers and images. Work on an Academy
   feature branch. Install the dependencies with Python 3.13 or later.
2. Keep the existing selection or change `ids` and `categories` in the lock.
   Their union determines which products are eligible. Explicit withdrawal
   overrides both lists. A missing status means active. With version 1.1.0,
   the calendar remains selected but hidden. Restoring it upstream and
   updating the pin puts it back in its original position.
3. Set `COMPANY_SHA` to the approved 40-character commit. Run the following
   from the repository root. The pin command verifies both files, selection,
   media and purchase options before replacing the lock. It cannot change
   the trusted schema hash or rewrite any card by hand.

```sh
python -m pip install -r requirements-dev.txt
python -m playwright install chromium --only-shell
python -m academy.shop --pin "$COMPANY_SHA"
git diff -- store.lock.json
python -m academy.build
python -m pytest -q tests/test_shop.py tests/test_browser.py -k 'Shop or VisualMatrix'
```

4. Review the screenshots under `build/screens` and open both languages
   at `/#shop` using `python -m academy.serve`. Check the Telegram shop link
   separately from the format links. Identical seller URLs can occur in
   different formats. Keep every enabled occurrence. Direct offers stay
   disabled. Run the [full checks](../CONTRIBUTING.md) and submit a PR.

For an ordinary catalog update only the lock changes. A changed schema
requires a separate compatibility review before adjusting `SCHEMA_SHA256`
in [the adapter](../academy/shop.py). A new product or photograph needs
a reviewed Academy WebP. Map its product ID to the cover followed by the
gallery in display order. Each entry binds the original digest and filename
to one local filename and its SHA-256. Both pinning and building decode each selected WebP
with Pillow. Its aspect ratio must match the declared original dimensions
within 1% to allow for rounding during resizing. Keep the optimized files
independent of the original resolution. Do not copy
another site's templates or modify storage objects.

## Rollback

Restore a known good **Academy** commit on a branch and rebuild. For a pin-only
change, set `GOOD_ACADEMY_SHA` to a revision containing the accepted lock.

```sh
git restore --source="$GOOD_ACADEMY_SHA" -- store.lock.json
python -m academy.build
python -m pytest -q tests/test_shop.py tests/test_browser.py -k 'Shop or VisualMatrix'
```

If the media mapping or schema contract changed too, restore compatible
versions in the same PR. Check for withdrawn items before approving a rollback.
A failed fetch or invalid input leaves the last successful build untouched.
Keep serving the accepted artifact during an outage and retry after recovery.
