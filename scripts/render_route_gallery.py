"""Render recorded live street routes against intended outlines, without API calls."""
import argparse
from html import escape
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from route_planner.geometry import project


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=Path('evaluation/map/live-results.json'))
    parser.add_argument('--output', type=Path, default=Path('evaluation/map/live-gallery.svg'))
    args = parser.parse_args()
    records = json.loads(args.input.read_text())['results']
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="1330" viewBox="0 0 1200 1330">',
             '<rect width="1200" height="1330" fill="#f5f7f0"/>',
             '<style>text{font-family:Arial,sans-serif;fill:#274537}.heading{font-size:24px;font-weight:bold}.title{font-size:16px;font-weight:bold}.small{font-size:13px}</style>',
             '<text x="30" y="38" class="heading">Real street routing · walking and bicycle</text>',
             '<text x="30" y="65" class="small">Orange dashed: intended star · Green: actual openrouteservice route · fixed 1.5 km placement</text>']
    for i, record in enumerate(records):
        x, y = 20+(i%2)*590, 85+(i//2)*395
        parts += [f'<rect x="{x}" y="{y}" width="570" height="375" rx="10" fill="white"/>',
                  f'<text x="{x+18}" y="{y+28}" class="title">{escape(record["location"])} · {escape(record["request"]["mode"])}</text>']
        if record['status'] != 'success':
            parts.append(f'<text x="{x+18}" y="{y+60}" class="small">Routing failed: {escape(str(record.get("error")))}</text>')
            continue
        result = record['result']
        lines = [[project(*p, record['request']['center']) for p in result[name]['coordinates']] for name in ('ideal','route')]
        points = [p for line in lines for p in line]
        left, right = min(p[0] for p in points), max(p[0] for p in points)
        bottom, top = min(p[1] for p in points), max(p[1] for p in points)
        scale = min(510/max(1,right-left), 260/max(1,top-bottom))
        cx, cy = (left+right)/2, (bottom+top)/2
        for line, color, width, dash in ((lines[1],'#237052',2.3,''),(lines[0],'#df8037',2,'stroke-dasharray="6 4"')):
            polyline = ' '.join(f'{x+285+(px-cx)*scale:.2f},{y+180-(py-cy)*scale:.2f}' for px,py in line)
            parts.append(f'<polyline points="{polyline}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round" {dash}/>')
        fit = result['fit']
        label = 'POOR FIT' if fit['poor_fit'] else 'Within configured thresholds'
        parts += [f'<text x="{x+18}" y="{y+330}" class="small">{result["distance_m"]/1000:.2f} km · {round(result["duration_s"]/60)} min · deviation {fit["deviation_p95_m"]:.0f} m · ratio {fit["length_ratio"]:.2f}×</text>',
                  f'<text x="{x+18}" y="{y+352}" class="small">{label} · {result["attempts"]} routing pass(es)</text>']
    parts += ['<text x="30" y="1303" class="small">© openrouteservice.org by HeiGIT · Map data © OpenStreetMap contributors · Local service measurements, not cloud benchmarks</text></svg>']
    args.output.parent.mkdir(parents=True,exist_ok=True)
    svg = '\n'.join(parts)
    args.output.write_text(svg)
    try:
        import resvg_py
    except ImportError:
        print(f'Wrote {args.output}; install the evaluation/catalog extras to also render PNG.')
    else:
        args.output.with_suffix('.png').write_bytes(resvg_py.svg_to_bytes(svg_string=svg))
        print(f'Wrote {args.output} and PNG preview')


if __name__ == '__main__':
    main()
