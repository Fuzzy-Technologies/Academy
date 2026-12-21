# Two offline mathematics lessons

Build from the repository root with Python 3.13 or later. No server, site
configuration, account or payment is involved.

```sh
python -m examples.hampel.build
```

The first build downloads the same pinned runtime, fonts and KaTeX as
Academy plus two checksum-verified license files. Later builds can reuse
`.cache`. The exports go to `examples/hampel/build/`. Copy either file
by itself and open it directly in a modern browser with JavaScript enabled.
The notebook also requires WebAssembly and DecompressionStream for its
embedded gzip-compressed Python runtime.
Both start in Russian and include English and two color themes.

- **Hampel-Lab.html** runs two guided experiments. Compare the upper wick
  of candle 67 against different neighborhoods, then move a section across
  a radial wave. Change parameters, select a point, rotate the surface
  and test your reasoning. All calculations on this page use JavaScript.
- **Hampel-Notebook.html** embeds WebAssembly Python via Pyodide. Six
  editable cells share a worker. Shift+Enter replays the notebook through the selected
  cell from a clean namespace. Run all does this for all six cells. The
  worker stays warm until Stop, timeout or page close. Edits survive errors. Save a clean `.ipynb` to keep code,
  data and explanations before closing. The linked canvas views live in
  the HTML page. No packages are installed at runtime.

The 75 synthetic OHLC observations in [candles.csv](candles.csv) use
arbitrary points. Wicks are measured to two decimal places. Each window
includes the observation and shifts inward at the endpoints. Strict
inequality keeps exact boundary values inside. A zero MAD flags every
departure from the median. Counts describe a finite grid, with connecting
faces only for visualization. This independent example uses the standard
library and adapts the question in the [Hampel filtering example](https://github.com/Fuzzy-Technologies/TKSBrokerAPI/blob/a2973ee032b6302c560e5d58b4ab8a1b86c8eef6/docs/examples/HampelFilteringExample.ipynb).
It does not reproduce a product implementation or require market access.

These are public synthetic examples, separate from the catalog, grading and
the Academy runner. Only the two assembled files are portable. The HTML
sources in this directory are templates.

## Verify

With the [development dependencies and Chromium](../../CONTRIBUTING.md)
installed, run the offline tests individually or as part of the full suite.

```sh
python -m pytest -q tests/test_hampel_examples.py
```

## По-русски

Запустите `python -m examples.hampel.build` из корня проекта. Для первой
сборки нужен интернет. Из `examples/hampel/build/` можно взять любой
из двух HTML-файлов и открыть его в браузере без сети. В лаборатории
сравните окна 5, 45 и 75 при пороге 3, затем исследуйте сечения волны.
В тетради измените код в третьей ячейке и нажмите Shift+Enter.
Перед закрытием скачайте свои правки в формате Jupyter. Для работы
с графиками сохраните сам HTML.
