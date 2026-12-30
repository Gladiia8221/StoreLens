import json, re, math
from collections import defaultdict

def main(raw, catalog, grid):
    m = re.fullmatch(r' *([0-9]+) *[xX×] *([0-9]+) *', str(grid))
    if not m: raise ValueError('grid must be RxC')
    rows, cols = map(int, m.groups())
    if not (1 <= rows <= 6 and 1 <= cols <= 12): raise ValueError('grid out of range')
    products = json.loads(catalog)
    if not isinstance(products, list): raise ValueError('catalog must be array')
    allowed = {p.get('sku') for p in products if isinstance(p, dict) and isinstance(p.get('sku'), str)}
    if not allowed: raise ValueError('empty SKU catalog')
    if isinstance(raw, str): raw = json.loads(raw)
    items = raw.get('observations', []) if isinstance(raw, dict) else []
    if not isinstance(items, list): raise ValueError('observations must be array')
    by_cell = defaultdict(list)
    discarded = 0
    for v in items:
        if not isinstance(v, dict): discarded += 1; continue
        r, c = v.get('row'), v.get('col')
        if type(r) is not int or type(c) is not int or not (1 <= r <= rows and 1 <= c <= cols): discarded += 1; continue
        by_cell[(r,c)].append(v)
    output = []
    for r in range(1, rows+1):
        for c in range(1, cols+1):
            candidates = by_cell[(r,c)]
            status, sku, score, reason = 'unknown', None, 0.0, '缺漏或重复货位，需复核'
            if len(candidates) == 1:
                v = candidates[0]
                status, sku, score = v.get('observation'), v.get('observed'), v.get('score')
                reason = str(v.get('reason', ''))[:300]
                if type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 1:
                    status, sku, score, reason = 'unknown', None, 0.0, '分数无效，需复核'
                elif status not in ('visible','empty','unknown'):
                    status, sku, reason = 'unknown', None, '观察类别无效，需复核'
                elif status == 'visible' and (not isinstance(sku,str) or sku not in allowed or score < 0.70):
                    status, sku, reason = 'unknown', None, '目录外或低置信 SKU，需复核；' + reason
                elif status == 'empty' and score < 0.70:
                    status, sku, reason = 'unknown', None, '低置信空位，需复核；' + reason
                if status != 'visible': sku = None
            output.append({'row':r,'col':c,'observation':status,'observed':sku,'score':score,'reason':reason})
    summary = {s:sum(x['observation']==s for x in output) for s in ('visible','empty','unknown')}
    summary.update({'total':len(output),'discarded_out_of_grid':discarded,'duplicate_cells':sum(len(v)>1 for v in by_cell.values()),'missing_cells':sum(not by_cell[(r,c)] for r in range(1,rows+1) for c in range(1,cols+1)), 'human_review_required':True})
    return {'result_json':json.dumps({'observations':output,'validation_summary':summary},ensure_ascii=False)}
