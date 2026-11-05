"""Blind assistant-reviewed diagnostic, explicitly not a human gold benchmark."""
import json
from pathlib import Path
from batch_extract_v2 import ROOT,rows

# Frozen from reading the complete sampled source texts before inspecting their
# Flash/Pro outputs. These are AI-reviewed references, not independent human gold.
REFERENCE={
735:(True,'Specific historic US sanctions on firms transporting Iranian oil.'),
1257:(False,'Blog tag archive; author advocates boycott, no government action.'),
1438:(False,'Church canonical restrictions, not an economic foreign-policy measure.'),
1262:(True,'Historic US sanctions on Zimbabwe and additions to an officials list.'),
1493:(False,'Consumer and trader boycott survey, no government restriction.'),
539:(True,'Reported US plan for asset freezes on Chinese/Hong Kong officials; historical actions also present.'),
972:(True,'Historic Chinese trade restrictions on Australian exports; domestic steel reduction is not an external sanction.'),
1295:(True,'Specific Chinese sanctions on former US officials; economic instrument unstated.'),
512:(True,'Explicit US import restrictions and sanctions on XPCC-associated suppliers; corporate boycotts excluded.'),
1441:(False,'A poll supports hypothetical sanctions; no government policy action.'),
1291:(True,'US Xinjiang import ban and historic sanctions on a paramilitary group.'),
1327:(True,'Australian sanctions on Russian and Iranian persons/entities.'),
1603:(False,'Diplomatic visit and economic cooperation without a restriction.'),
1719:(False,'Private publisher severs a commercial relationship with a cartoonist.'),
724:(True,'Specific existing Chinese tariffs on Australian exports; talks do not constitute a new removal.'),
1390:(True,'Australian asset-dealing restrictions on a named Russian hacker.'),
1218:(True,'Japanese export bans and asset freezes on Russian targets with future effectiveness.'),
614:(True,'US Huawei export controls and revocation of chip supply licences.'),
1242:(False,'Comedian comments on voluntary consumer boycott.'),
1552:(False,'Domestic national-park nonresident fees; no foreign-policy punitive restriction.'),
826:(False,'Trade-war effects and tariff criticism without an identifiable concrete government action in the supplied text.'),
1659:(False,'Radio programme page and survey navigation.'),
1451:(False,'Domestic mortgage boycott and housing slowdown.'),
1004:(True,'US sanctions on named scam entities; Chinese-language is not Chinese nationality.')}

HOLDOUT={
552:(False,'A current homepage replacing an older page; a generic tariff headline is not an identifiable policy action.'),
1413:(False,'Private beauty-pageant boycott, not a government economic restriction.'),
727:(True,'Specific Chinese sanctions announcement against Lockheed Martin.'),
869:(True,'Chinese sanctions on US persons/entities and US withdrawal of Hong Kong preferential treatment.'),
555:(True,'Chinese business prohibitions against US/Canadian targets and historic US restrictions on Chinese firms.'),
1261:(True,'Canadian and Australian sanctions on named Russian entities/persons.'),
1106:(True,'US export restrictions on Nvidia chips for China.'),
943:(True,'Specific historic Chinese sanctions against Pelosi and family; instrument unstated.'),
1757:(False,'Diplomat expulsions only, without economic restrictions.'),
545:(True,'China removes import restrictions on Australian abattoirs and other goods.'),
637:(True,'US announces sanctions and export controls on Iranian military-related targets.'),
797:(True,'Historic US sanctions on Chinese firms supplying Russia; NATO impose-cost comments alone are insufficient.'),
978:(True,'Specific US AI-chip export controls and diffusion rules in a stock commentary.'),
1048:(True,'US petroleum sanctions and UN reinstated sanctions/arms embargo against Iran.'),
886:(True,'US/Ukraine sanctions on named Chinese firms and an investment takeover blocked for national security.'),
939:(False,'Domestic lockdown, property downturn and consumer mortgage boycott, not an external restriction.')}

def metrics(pred,reference=REFERENCE):
    tp=fp=fn=tn=0;details=[]
    for rank,(expected,reason) in reference.items():
        if rank not in pred:raise ValueError(f'Challenge rank {rank} missing')
        found=bool(pred[rank]['annotation']['actions'])
        tp+=found and expected;fp+=found and not expected;fn+=not found and expected;tn+=not found and not expected
        details.append({'rank':rank,'reference_has_supported_action':expected,'predicted_has_action':found,'agrees':found==expected,'source_reason':reason})
    p=tp/(tp+fp) if tp+fp else 0;r=tp/(tp+fn) if tp+fn else 0
    return {'n':len(reference),'tp':tp,'fp':fp,'fn':fn,'tn':tn,'agreement':round((tp+tn)/len(reference),4),
            'precision_vs_assistant_reference':round(p,4),'recall_vs_assistant_reference':round(r,4),
            'f1_vs_assistant_reference':round(2*p*r/(p+r),4) if p+r else 0,'details':details}

def main():
    out=ROOT/'交付包';out.mkdir(exist_ok=True)
    flash={r['candidate_rank']:r for r in rows(ROOT/'data/v2/flash_all.jsonl')}
    final={r['candidate_rank']:r for r in rows(ROOT/'data/v2/audited_all.jsonl')}
    gated={r['candidate_rank']:r for r in rows(ROOT/'data/v2/scope_filtered_all.jsonl')}
    report={'sampling_seed':20261104,'sample_size':24,
        'sample_design':'3 randomly chosen candidate ranks >500 per year-group 2019_or_earlier,2020,...,2026; body<5500 chars',
        'reference_type':'blind current-assistant source review; not human gold or independent factual verification',
        'scope':'whether supplied article supports any concrete government economic restriction action, including historical and outside-Pacific actions',
        'flash':metrics(flash),'audited':metrics(final),
        'scope_filtered':metrics(gated) if gated else None,
        'heldout_assistant_review':{'sampling_seed':20261106,'sample_size':16,'used_for_prompt_tuning':True,
            'role':'Initially reserved; subsequently used to design recall reconciliation. Now a development diagnostic, not a final held-out test.',
            'sample_design':'2 per year-group, rank>500, body<4500 chars, excludes development diagnostic',
            'flash':metrics(flash,HOLDOUT),'audited':metrics(final,HOLDOUT),'scope_filtered':metrics(gated,HOLDOUT)},
        'diagnostic_used_for_scope_prompt_refinement':True,
        'human_gold_factual_precision':None,'interpretation':'Development diagnostic used to refine the scope prompt. Not a held-out test and not human-gold factual accuracy.'}
    (out/'challenge_evaluation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'data/v2/challenge_reference_v1.json').write_text(json.dumps(REFERENCE,ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'data/v2/holdout_reference_v1.json').write_text(json.dumps(HOLDOUT,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:{m:v for m,v in report[k].items() if m!='details'} for k in ['flash','audited']},indent=2))

if __name__=='__main__':main()
