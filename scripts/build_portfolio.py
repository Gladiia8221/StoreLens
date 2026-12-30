"""Build static recruiter portfolio from a verified offline artifact and local test receipts."""
from pathlib import Path
import argparse,json,re,shutil,hashlib
ROOT=Path(__file__).resolve().parents[1]
def build(output,demo,pylog,jslog,preflight):
    r=json.loads((ROOT/'benchmark/decision/report.json').read_text())
    p=json.loads(preflight.read_text())
    py=pylog.read_text();js=jslog.read_text()
    n=re.search(r'Ran (\d+) tests? in .*\n\nOK\b',py)
    j=re.search(r'(\d+) offline workflow checks passed',js)
    if not n or not j or p['source_scan']['findings'] or r['question_count']!=r['question_passed'] or r['metric_checks']!=r['metric_passed']:
        raise ValueError('Passing local test logs and preflight required')
    if hashlib.sha256(demo.read_bytes()).hexdigest()!=p['offline']['sha256']:
        raise ValueError('Demo changed after release check')
    output.mkdir(parents=True,exist_ok=True)
    template=(ROOT/'portfolio/index.html').read_text()
    fields={'PY_TESTS':n.group(1),'JS_CHECKS':j.group(1),'QUESTION':str(r['question_passed']),'METRIC':str(r['metric_passed'])}
    for k,v in fields.items():template=template.replace('@@'+k+'@@',v)
    assert '@@' not in template
    (output/'index.html').write_text(template)
    shutil.copyfile(demo,output/'demo.html')
    shutil.copyfile(ROOT/'fixtures/v14/variant_shelf.png',output/'shelf-demo.png')
    shutil.copyfile(ROOT/'benchmark/decision/report.json',output/'decision-report.json')
    shutil.copyfile(preflight,output/'release-check.json')
    shutil.copyfile(ROOT/'docs/service_api_acceptance_v22.json',output/'service-api-acceptance.json')
    shutil.copyfile(ROOT/'docs/vision_budget_report_v23.json',output/'vision-budget-report.json')
    for source,target in [('v20_baseline_report.json','challenge-baseline.json'),('v21_regression_report.json','challenge-regression.json'),('followup_report.json','challenge-followup.json')]:
        shutil.copyfile(ROOT/'benchmark/decision_live'/source,output/target)
    for source,target in [('portfolio/pilot.html','pilot.html'),('benchmark/eval_v24/report.json','eval-v24.json'),('docs/enterprise_http_v30.json','enterprise-http.json'),('docs/PRD_V3.0.md','PRD.md'),('docs/商业试点与验收_V2.6.md','pilot-plan.md')]:
        shutil.copyfile(ROOT/source,output/target)
    print(json.dumps({'output':str(output),'test_counts':fields,'files':[p.name for p in sorted(output.iterdir())]},ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--demo',type=Path,required=True);p.add_argument('--python-log',type=Path,required=True);p.add_argument('--js-log',type=Path,required=True);p.add_argument('--preflight',type=Path,required=True)
    a=p.parse_args();build(a.output,a.demo,a.python_log,a.js_log,a.preflight)
