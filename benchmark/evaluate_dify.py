"""Re-score real Dify console output without making API calls."""
from pathlib import Path
import json,csv,statistics
from decimal import Decimal
from benchmark.evaluate import summarize,ratio
ROOT=Path(__file__).resolve().parents[1]
EVIDENCE=ROOT/'benchmark'/'dify'
TIMES={'warm':11.656,'cool':9.556,'warm_v2':11.661,'cool_v2':9.811}
def main():
    rows=[]; per=[]
    for version,suffix in [('original',''),('strict','_v2')]:
        for case in ('warm','cool'):
            name=case+suffix
            truth=json.loads((EVIDENCE/f'{case}_truth.json').read_text())
            out=json.loads((EVIDENCE/f'{name}_result.json').read_text())
            validated=json.loads(out['result_json'])
            raw=out['raw_observations']['observations']
            usage=json.loads((EVIDENCE/f'{name}_llm.json').read_text())['usage']
            catalog={p['sku'] for p in json.loads((EVIDENCE/f'{case}_catalog.json').read_text())}
            index={(x['row'],x['col']):x for x in raw}
            data=[]
            for x in validated['observations']:
                t=truth[x['row']-1][x['col']-1];status='empty' if t is None else 'unknown' if t=='UNKNOWN' else 'visible'
                r=index.get((x['row'],x['col']),{})
                data.append(dict(case=case,version=version,**x,truth_status=status,truth_sku=t if status=='visible' else None,brand_hint='',raw_observation=r.get('observation'),raw_sku=r.get('observed'),raw_score=r.get('score'),correct=x['observation']==status and (status!='visible' or x['observed']==t),outside_catalog=r.get('observation')=='visible' and r.get('observed') not in catalog))
            assert len(data)==sum(map(len,truth)) and len({(x['row'],x['col']) for x in data})==len(data)
            rows+=data
            metrics=summarize(data);metrics.pop('brand_correct');metrics.pop('brand_recall')
            per.append(dict(case=case,version=version,elapsed_s=TIMES[name],total_tokens=usage['total_tokens'],reported_model_cost_usd=usage['total_price'],raw_outside_catalog=sum(x['outside_catalog'] for x in data),correct=sum(x['correct'] for x in data),**metrics))
    aggregate=[]
    for version in ('original','strict'):
        subset=[x for x in rows if x['version']==version]; runs=[x for x in per if x['version']==version]
        m=summarize(subset);m.pop('brand_correct');m.pop('brand_recall')
        aggregate.append(dict(version=version,images=len(runs),correct=sum(x['correct'] for x in subset),raw_outside_catalog=sum(x['outside_catalog'] for x in subset),median_s=round(statistics.median(x['elapsed_s'] for x in runs),3),reported_model_cost_usd=str(sum(Decimal(x['reported_model_cost_usd']) for x in runs)),**m))
    report=dict(model='gpt-4o-mini',dataset='同一暖光与冷光生成式模拟货架，2 张图、24 个独立货位。先标注后测试；提示词在本组上调整，非持出集。',temperature=.7,run_scope='4 次 Dify Test Run 成功；另 1 次首次运行因正则转义故障失败，模型仍返回响应。非 Service API 调用。',per_image=per,aggregate=aggregate,failures=[x for x in rows if not x['correct']],warning='小样本单次配对复测；不能归因到提示词的因果效果，也不能外推到实际门店。工作流成功不等于识别正确；满置信度仍有错判。')
    (EVIDENCE/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    with (EVIDENCE/'slots.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    print(json.dumps(aggregate,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
