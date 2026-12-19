# Two-hole plate demo

From the root of an installed checkout, run the following with a new destination.

```sh
python examples/plate_demo/build.py --out plate-preview
```

Open `plate-preview/space/index.html` in a browser. It embeds all four STL
files and their verification results. Switch parts or languages and compare
the mesh with the intended rim. No server, browser upload or network
connection is required.

The builder runs [the plate example](../cad_plate.py) against the
[shared drawing](../cad/plate.json). It stops if the measured verdicts,
closure or bore checks disagree with the fixture labels.

The two output directories are independent. The contents of `space/` form a
[static Hugging Face Space](https://huggingface.co/docs/hub/spaces-sdks-static).
The contents of `dataset/` form a dataset with one test split in
`cases.jsonl`, four binary STLs, the drawing and the full check report.
The command only writes local files.
