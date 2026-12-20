"""Operation-specific controls, separate from the common tool page."""
from PySide6.QtCore import Signal, Qt, QSignalBlocker
from PySide6.QtWidgets import (QWidget,QFormLayout,QSizePolicy,QSpinBox,QDoubleSpinBox,QLineEdit,QCheckBox,QPushButton,QHBoxLayout,QLabel,QSlider)


class AdvancedOptions(QWidget):
    changed=Signal()
    def __init__(self,parent=None):
        super().__init__(parent); self.form=QFormLayout(self); self.form.setContentsMargins(0,0,0,0); self.form.setSpacing(8); self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows); self.fields={}; self.rectangle_sliders={}

    def configure(self,operation,*,ocr_engine='an offline OCR engine'):
        while self.form.rowCount(): self.form.removeRow(0)
        self.fields={}; self.rectangle_sliders={}
        def add(key,title,w,signal,getter):
            caption=QLabel(title); caption.setWordWrap(True); caption.setBuddy(w); w.setAccessibleName(title); w.setMinimumHeight(36); self.form.addRow(caption,w); self.fields[key]=(w,getter); signal.connect(lambda *_:self.changed.emit()); return w
        def number(key,title,low,high,value,decimal=False):
            w=QDoubleSpinBox() if decimal else QSpinBox(); w.setRange(low,high); w.setValue(value)
            return add(key,title,w,w.valueChanged,w.value)
        def text(key,title,value='',password=False):
            w=QLineEdit(value)
            if password: w.setEchoMode(QLineEdit.EchoMode.Password)
            return add(key,title,w,w.textChanged,w.text)
        def check(key,title,default=False):
            w=QCheckBox(); w.setChecked(default); return add(key,title,w,w.toggled,w.isChecked)
        def hint(message):
            w=QLabel(message); w.setWordWrap(True); w.setProperty('muted',True); self.form.addRow(w)
        if operation=='target':
            w=number('target_kb','Maximum image size (KB)',1,100000,500)
            row=QWidget(); layout=QHBoxLayout(row); layout.setContentsMargins(0,0,0,0)
            for kb in (100,500,1000):
                b=QPushButton(f'{kb} KB'); b.setMinimumHeight(36); b.setAccessibleName(f'Target {kb} KB'); b.clicked.connect(lambda _,v=kb:w.setValue(v)); layout.addWidget(b)
            self.form.addRow(row); hint('Keeps each input format. May reduce image dimensions to meet the maximum. 1 KB = 1000 bytes.')
        if operation in ('image_redact','pdf_redact'):
            check('redact','Choose redaction area (required)'); hint('Opaque black rectangle on every selected image or PDF page. Inspect output; originals remain sensitive.')
            self.add_rectangle()
        if operation in ('extract','reorder'): text('pages','Page numbers, e.g. 3,1,2,4-6'); hint('Use unique pages or ranges in output order.' + (' Enter every page exactly once.' if operation=='reorder' else ''))
        if operation=='split':
            check('every_page','Save each page separately',True); text('groups','PDF groups, e.g. 1,3;2,4'); check('remaining','Save remaining pages together'); hint('Separate groups with semicolons. Unselected pages are omitted unless remaining pages is checked.')
        if operation in ('protect_pdf','unlock_pdf'):
            text('password','PDF password',password=True); hint('8–32 printable ASCII characters. Keep your password safe.' if operation=='protect_pdf' else 'Use only an authorized password. No guessing or bypass.')
        if operation in ('split','pdf_redact'): number('preview_page','Preview page',1,200,1)
        if operation in ('pdf_compress','pdf_redact','clean_pdf'): hint('Rasterized copy: searchable text, links and forms are lost.')
        if operation=='ocr': hint(f'Uses {ocr_engine}. Exports recognized text; does not create a searchable PDF.')
        self.setVisible(self.form.rowCount()>0)

    def add_rectangle(self):
        """Two synchronized representations of the existing percentage options."""
        heading=QLabel('Rectangle (% from top-left)'); heading.setProperty('section',True)
        self.form.addRow(heading)
        names={'x':'Left','y':'Top','w':'Width','h':'Height'}
        initial={'x':10,'y':10,'w':80,'h':80}
        boxes={}
        scale=100
        for key,title in names.items():
            row=QWidget(); layout=QHBoxLayout(row)
            layout.setContentsMargins(0,0,0,0)
            layout.setSpacing(10)

            caption=QLabel(title)
            caption.setMinimumWidth(70)

            slider=QSlider(Qt.Orientation.Horizontal)
            slider.setAccessibleName(f'{title} percentage slider')
            slider.setSingleStep(1)
            slider.setPageStep(100)
            slider.setMinimumHeight(30)

            box=QDoubleSpinBox()
            box.setDecimals(2)
            box.setRange(
                0 if key in ('x','y') else 1,
                99 if key in ('x','y') else 100
            )
            box.setValue(initial[key])
            box.setMinimumHeight(36)
            box.setAccessibleName(f'{title} (%)')
            box.setSuffix(' %')
            box.setFixedWidth(125)

            caption.setBuddy(box)

            layout.addWidget(caption)
            layout.addWidget(slider,1)
            layout.addWidget(box)

            self.form.addRow(row)
            self.rectangle_sliders[key]=slider
            boxes[key]=box
            self.fields[key]=(box,box.value)

        def sync():
            # Moving the origin clamps the remaining width/height, to keep the rectangle valid.
            # Suppress intermediate signals so previews only see a valid, final rectangle.
            for origin,extent in (('x','w'),('y','h')):
                with QSignalBlocker(boxes[extent]):
                    boxes[extent].setMaximum(round(100-boxes[origin].value(),2))
            for key,box in boxes.items():
                slider=self.rectangle_sliders[key]
                with QSignalBlocker(slider):
                    slider.setRange(round(box.minimum()*scale),round(box.maximum()*scale))
                    slider.setValue(round(box.value()*scale))

        def changed(*_):
            sync(); self.changed.emit()

        sync()
        for key,box in boxes.items():
            box.valueChanged.connect(changed)
            self.rectangle_sliders[key].valueChanged.connect(lambda value,b=box:b.setValue(value/scale))

    def values(self):
        options={key:getter() for key,(_,getter) in self.fields.items()}
        if 'x' in options: options['rect']=tuple(options[k] for k in ('x','y','w','h'))
        return options

    def clear_password(self):
        if 'password' in self.fields: self.fields['password'][0].clear()
