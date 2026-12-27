# TopoTool v2.1: scientific documentation record

## Scope and attribution

Streamlit adaptation: Mohammad Shaito, Ph.D. Original research: Qianjin Zheng, Shihab Uddin and Adnan Rajib, H2I Lab, University of Texas at Arlington. [Original notebook](https://tinyurl.com/CT-TWITool). Preserve existing licensing and attribution. This initial record is based on the repository README and prior development records, not a new source audit.

## Scientific workflow

30 m UTM grid; buffered D8 routing; standard and optional legacy TWI; configurable minimum slope; building-source selection.

Relevant code: topotool.py, location_tools.py, app.py. See the repository README for existing installation, workflow and deployment instructions. Exact function-level equations, units and notebook-cell correspondence require source review before certification.

## Historical validation and limitations

Arlington 3.16 km² benchmark: 100% valid TWI coverage; coverage is not accuracy. Historical v2.0/v2.1 raster parity is limited to tested inputs.

These are historical results, not tests rerun for this documentation commit. Do not interpret regression parity as independent scientific accuracy.

## Reproducibility checklist

- Record commit SHA, Python version and installed dependency versions.
- Record source dataset identifiers, retrieval date, input parameters, units and spatial or temporal coverage.
- Archive input fixtures, output tables and applicable raster metadata; exclude credentials and private inputs.
- Run existing repository tests and compare identical-input outputs against the baseline.
- Before changing Python comments or docstrings, compare parsed executable ASTs, compile both revisions and rerun regression tests. Record failures and skipped checks explicitly.

## Change control

This initial documentation file adds no executable code. Keep production main unchanged until review. Detailed function documentation, verified notebook mapping and fresh regression results are pending.
