"""Extract the verbatim presenter script from the validated slide deck."""
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

deck=Path('ppt/ScaleReplay_V2.pptx')
with zipfile.ZipFile(deck) as z:
    def texts(name):
        return [node.text for node in ET.fromstring(z.read(name)).iter('{http://schemas.openxmlformats.org/drawingml/2006/main}t') if node.text]
    lines=['# ScaleReplay 第二版逐页讲稿']
    for i in range(1,16):
        title=texts(f'ppt/slides/slide{i}.xml')
        cues=texts(f'ppt/notesSlides/notesSlide{i}.xml')
        assert cues[0]=='Notes' and 'Sources' in cues and cues.index('Sources')>=3
        lines.append(f'## 第 {i} 页　'+(title[1] if i==1 else title[0]))
        lines+=cues[1:cues.index('Sources')]
    Path('ppt/V2_逐页讲稿.md').write_text('\n\n'.join(lines)+'\n',encoding='utf-8')
    print('15 pages verified')
