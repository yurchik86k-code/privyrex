"""Synthetic discovery and human-reviewed policy workflow, no raw values printed."""
import privyrex
import json
import pandas as pd
from privyrex import PIIScanner, PrivacyEngine


def main():
    frame=pd.DataFrame({
        'email':['demo@example.invalid','not-an-email'],
        'phone':['+7 (700) 000-00-00',None],
        'card_number':['4242 4242 4242 4242',None],
        'full_name':['TEST A','TEST B'],
        'amount':[100,200],
    })
    report=PIIScanner().scan_pandas(frame)
    print(f'Privyrex v{privyrex.__version__} | synthetic discovery')
    print(json.dumps(report.summary(),indent=2,ensure_ascii=True))
    print(report.generate_yaml())
    rules=report.generate_policy()
    assert all(v['method']=='suppress' for v in rules['columns'].values())
    # Simulated human review of this known synthetic schema only.
    rules['columns']['amount']={'classification':'non_pii','method':'keep'}
    protected=PrivacyEngine.from_dict(rules).transform_pandas(frame).data
    assert protected.drop(columns=['amount']).isna().all().all()
    assert protected['amount'].sum()==300
    assert report.columns[0].findings[0].kind=='EMAIL'
    print('Discovery: PASS')
    print('Conservative policy draft: PASS')
    print('Reviewed policy integration: PASS (sum=300)')

if __name__=='__main__':
    main()
