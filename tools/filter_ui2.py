import json, re

all_ui = json.load(open('all_ui_strings.json', encoding='utf-8'))
d = json.load(open('dist/zh-CN.json', encoding='utf-8'))
strings = d['strings']

NOISE_PAT = re.compile(
    r'^(Controls |Whether |Enable/disable|Enables? |Defines |Specifies |Determines |When enabled, the |Explicit |'
    r'Limit the |The (?:font|height|width|maximum|probability|opening|closing|position|text document)|Stick to|'
    r'Emulate |Render |Scroll |Move |Focuses |Fold |Unfold |Select (?:to|from|next|previous|the text|editor)|'
    r'Go to (?:locations|next placeholder|the )|Peek |Open (?:a new|definition)|Hide |'
    r'Show (?:or |the |all unchanged|codeLens|collapsed|definition|editor|expanded|next inline|previous inline|unchanged)|'
    r'Toggle |Transform |Transpose |Trigger |Insert |Convert |Copy (?:Line|with)|Cut |'
    r'Delete (?:All|Line|Word|only|the word)|Change |Configure |Organize |Reset (?:Editor|Menu|Suggest)|'
    r'Suppresses |Special handling|Make scrolling|Merge multiple|Override |Use (?:DOM|indentation|the default|this for)|'
    r'Type a |Press .Enter|Set Selection|Cancel Selection|Execute command|Expected |Failed to open|Allow unicode|'
    r'Alternative command|Color of this|An array of|Options for|List of preferred|Kind of the|Monaco |Lm[A-Z]|@|&)'
)
DEV_PAT = re.compile(
    r'( — | • |Modal$|^Show (?:snack|toast)|Simulate |mock|Mock|playground|Playground|preview modal|'
    r'Test Snack|Storybook|not user-facing|Demo |demo |visualizer|Visualizer|Step [123] |'
    r'^Select item|^Option [123]$|^Stage:|Sine |Trail |Background bars|Level balancing|Sample waveform|'
    r'Audio Visualizer|Word Generator|Inspector|inspector)'
)

filtered = []
for k, info in all_ui.items():
    if k in strings:
        continue
    if NOISE_PAT.match(k) or DEV_PAT.search(k):
        continue
    if '\\' in k:
        continue
    if re.search(r'\.tsx?$|^\w+\.(?:js|ts|json|png|svg|md)$', k):
        continue
    if k.startswith('text-') or 'foreground/' in k or 'border/' in k or k.startswith('bg-'):
        continue
    if '(Beta)' in k:
        continue
    # 只要存在 ui 或 name_prop 位置
    filtered.append(k)

print('filtered candidate real UI strings:', len(filtered))
with open('ui_todo_2.txt', 'w', encoding='utf-8') as f:
    for i, k in enumerate(filtered):
        f.write(f"{i}\t{json.dumps(k, ensure_ascii=False)}\n")
