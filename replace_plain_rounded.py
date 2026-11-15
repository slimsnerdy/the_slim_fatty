import os
import re

pattern1 = re.compile(r'\brounded\b(?!-)')
pattern2 = re.compile(r'rounded-none\s+rounded-none')

def process_file(filepath):
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
    
    new_content = pattern1.sub('rounded-none', content)
    new_content = pattern2.sub('rounded-none', new_content)
    
    if new_content != content:
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(new_content)
        print(f"Updated {filepath}")

for root, _, files in os.walk('templates'):
    for file in files:
        if file.endswith('.html'):
            process_file(os.path.join(root, file))

