# -*- coding: utf-8 -*-
import pandas as pd
import re

df = pd.read_csv('true_data/查询告警日志.csv', encoding='utf-8-sig')
print(f'Total records: {len(df)}')

# 提取节点名称
sources = df['告警源'].unique()
print(f'Unique alarm sources: {len(sources)}')

# 从告警源中提取站点名称
nodes = set()
for src in sources:
    parts = str(src).split(':')
    if len(parts) >= 3:
        nodes.add(parts[2])

print(f'Site nodes: {len(nodes)}')
print('Site list:')
for n in sorted(nodes):
    print(f'  - {n}')

# 分析时间
print('\n=== Time Analysis ===')
df['发生时间'] = pd.to_datetime(df['发生时间'], errors='coerce')
df_sorted = df.sort_values('发生时间')

print(f'Start: {df_sorted["发生时间"].min()}')
print(f'End: {df_sorted["发生时间"].max()}')

# 通过业务ID识别样本
print('\n=== Service ID Analysis ===')
# 提取关键信息中的业务ID
def extract_service_ids(text):
    if pd.isna(text):
        return []
    return re.findall(r'\d{10,}', str(text))

# 收集所有业务ID
all_service_ids = []
for col in ['关键信息', '关联当前层业务']:
    ids = df[col].dropna().apply(extract_service_ids)
    for id_list in ids:
        all_service_ids.extend(id_list)

unique_service_ids = list(set(all_service_ids))
print(f'Unique service IDs found: {len(unique_service_ids)}')

# 通过业务ID分析样本
print('\n=== Sample Identification via Service IDs ===')
# 将业务ID作为样本标识
samples = {}
for idx, row in df.iterrows():
    sid_list = extract_service_ids(row.get('关键信息', ''))
    if not sid_list:
        sid_list = extract_service_ids(row.get('关联当前层业务', ''))

    if sid_list:
        sid = sid_list[0]
        if sid not in samples:
            samples[sid] = {
                'start': row['发生时间'],
                'end': row['发生时间'],
                'count': 0,
                'sources': set(),
                'alarm_types': []
            }
        samples[sid]['count'] += 1
        samples[sid]['end'] = row['发生时间']
        if pd.notna(row['告警源']):
            parts = str(row['告警源']).split(':')
            if len(parts) >= 3:
                samples[sid]['sources'].add(parts[2])
        if pd.notna(row['名称']):
            samples[sid]['alarm_types'].append(row['名称'])

# 按告警数量排序
sorted_samples = sorted(samples.items(), key=lambda x: x[1]['count'], reverse=True)

print(f'Total samples identified: {len(sorted_samples)}')
print('\nTop 15 samples by alarm count:')
for sid, info in sorted_samples[:15]:
    duration = (info['end'] - info['start']).total_seconds() / 60
    print(f'\n  Service ID: {sid}')
    print(f'    Alarms: {info["count"]}, Duration: {duration:.1f} min')
    print(f'    Sources: {list(info["sources"])}')
    print(f'    Alarm types: {len(set(info["alarm_types"]))} unique')

# 统计样本大小分布
sample_counts = [info['count'] for _, info in sorted_samples]
print(f'\nSample distribution:')
print(f'  Total samples: {len(sorted_samples)}')
print(f'  Alarms per sample - Mean: {sum(sample_counts)/len(sample_counts):.1f}, Max: {max(sample_counts)}, Min: {min(sample_counts)}')

# 划分样本
# 按告警数分布划分：大量、中等、小量
large_samples = [s for s in sorted_samples if s[1]['count'] > 50]
medium_samples = [s for s in sorted_samples if 10 < s[1]['count'] <= 50]
small_samples = [s for s in sorted_samples if s[1]['count'] <= 10]

print(f'\n=== Sample Categories ===')
print(f'Large (>50 alarms): {len(large_samples)}')
print(f'Medium (10-50 alarms): {len(medium_samples)}')
print(f'Small (<=10 alarms): {len(small_samples)}')

# 分析大样本的特征
print('\n=== Large Sample Analysis ===')
for sid, info in large_samples[:5]:
    print(f'\nService ID: {sid}')
    print(f'  Start: {info["start"]}')
    print(f'  End: {info["end"]}')
    print(f'  Duration: {(info["end"] - info["start"]).total_seconds()/60:.1f} min')
    print(f'  Sources: {list(info["sources"])}')
    alarm_type_counts = pd.Series(info['alarm_types']).value_counts()
    print(f'  Top alarm types:')
    for at, cnt in alarm_type_counts.head(5).items():
        print(f'    {at}: {cnt}')