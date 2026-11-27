"""桌面界面设计变量：基础色 → 语义色 → 控件样式。"""

PALETTE = {
    'white': '#ffffff', 'stone50': '#f3f6f5', 'stone100': '#eaf0ed',
    'stone200': '#dce5e0', 'stone500': '#71847a', 'stone900': '#1e342a',
    'green50': '#e7f3ed', 'green600': '#177653', 'green700': '#105c40',
    'navy900': '#14251f', 'navy800': '#20372d', 'red50': '#fcebe9',
    'red600': '#b74037', 'blue50': '#eaf1fb', 'blue600': '#356cab',
    'amber50': '#fff3df', 'amber600': '#95621e',
}
TOKENS = {
    'canvas': PALETTE['stone50'], 'surface': PALETTE['white'],
    'line': PALETTE['stone200'], 'text': PALETTE['stone900'],
    'muted': PALETTE['stone500'], 'primary': PALETTE['green600'],
    'primary_hover': PALETTE['green700'], 'primary_soft': PALETTE['green50'],
    'viewport': PALETTE['navy900'], 'viewport_line': PALETTE['navy800'],
    'danger': PALETTE['red600'], 'danger_soft': PALETTE['red50'],
}


def stylesheet():
    t = TOKENS
    css = """
    QMainWindow, QDialog { background: %(canvas)s; }
    QWidget { color: %(text)s; font-family: 'Microsoft YaHei UI', 'Microsoft YaHei', 'Segoe UI'; font-size: 13px; }
    QLabel { background: transparent; }
    QLabel[role="eyebrow"] { color: %(primary)s; font-size: 10px; font-weight: bold; }
    QLabel[role="muted"] { color: %(muted)s; font-size: 12px; }
    QLabel[role="metric"] { font-size: 16px; font-weight: bold; }
    QLabel[role="badge"] { background: %(primary_soft)s; color: %(primary)s; border-radius: 6px; padding: 5px 10px; font-size: 11px; }
    QLabel[tone="success"] { color: %(primary)s; }
    QLabel[tone="danger"] { color: %(danger)s; }
    QLabel[tone="muted"] { color: %(muted)s; }
    QLabel#titleLabel { font-size: 24px; font-weight: bold; }
    QLabel#brandMark { background: %(primary)s; color: %(surface)s; border-radius: 12px; font-size: 23px; font-weight: bold; }
    QLabel#confidenceValue { font-family: 'Segoe UI'; font-size: 30px; font-weight: bold; color: %(primary)s; }
    QLabel#detectedWaste { font-size: 21px; font-weight: bold; }
    QFrame[role="card"], QFrame#controlBar { background: %(surface)s; border: 1px solid %(line)s; border-radius: 12px; }
    QGroupBox { background: %(surface)s; border: 1px solid %(line)s; border-radius: 12px; margin-top: 12px; padding: 20px 14px 12px; font-weight: bold; }
    QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 18px; padding: 0 5px; color: %(text)s; }
    QGroupBox#visionPanel { background: %(viewport)s; border-color: %(viewport_line)s; padding: 16px 12px 12px; }
    QGroupBox#visionPanel::title { color: %(surface)s; background: %(viewport)s; border-radius: 4px; }
    QLabel#cameraViewport { color: %(muted)s; background: %(viewport)s; border: none; font-size: 15px; }
    QLabel#viewportHint { color: %(muted)s; font-size: 11px; }
    QFrame#wasteCard { border: none; border-radius: 9px; }
    QLabel[role="count"] { font-family: 'Segoe UI'; font-size: 29px; font-weight: bold; }
    QPlainTextEdit { background: %(canvas)s; border: 1px solid %(line)s; border-radius: 8px; padding: 7px; font-family: Consolas; font-size: 10px; selection-background-color: %(primary_soft)s; }
    QPushButton { background: %(surface)s; border: 1px solid %(line)s; border-radius: 8px; min-height: 38px; min-width: 78px; padding: 0 15px; font-weight: bold; }
    QPushButton:hover { background: %(primary_soft)s; border-color: %(primary)s; }
    QPushButton:pressed { background: %(line)s; }
    QPushButton:focus { border: 2px solid %(primary)s; }
    QPushButton:disabled { background: %(canvas)s; color: %(muted)s; border-color: %(line)s; }
    QPushButton#primaryButton { background: %(primary)s; color: %(surface)s; border-color: %(primary)s; min-width: 130px; }
    QPushButton#primaryButton:hover { background: %(primary_hover)s; }
    QPushButton#primaryButton:disabled { background: %(line)s; color: %(muted)s; border-color: %(line)s; }
    QPushButton#quietButton { border-color: transparent; background: transparent; color: %(muted)s; }
    QPushButton#quietButton:hover { background: %(danger_soft)s; color: %(danger)s; }
    QPushButton#clearLogButton { min-height: 24px; min-width: 60px; padding: 0 10px; font-size: 11px; }
    QSlider::groove:horizontal { border: none; height: 5px; border-radius: 2px; background: %(line)s; }
    QSlider::sub-page:horizontal { background: %(primary)s; border-radius: 2px; }
    QSlider::handle:horizontal { background: %(surface)s; border: 2px solid %(primary)s; width: 12px; margin: -5px 0; border-radius: 8px; }
    QSlider:disabled::sub-page:horizontal { background: %(line)s; }
    QSplitter::handle { background: transparent; width: 12px; height: 10px; }
    QScrollArea#detailScroll { background: transparent; border: none; }
    QScrollBar:vertical { background: %(canvas)s; width: 7px; margin: 0; }
    QScrollBar::handle:vertical { background: %(line)s; min-height: 24px; border-radius: 3px; }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
    QToolTip { background: %(text)s; color: %(surface)s; border: none; padding: 6px; }
    """ % t
    for category, color, background in (
        ('recyclable', PALETTE['blue600'], PALETTE['blue50']),
        ('kitchen', t['primary'], t['primary_soft']),
        ('hazardous', t['danger'], t['danger_soft']),
        ('other', PALETTE['amber600'], PALETTE['amber50']),
    ):
        css += ('QFrame#wasteCard[category="%s"] { background: %s; }'
                'QFrame#wasteCard[category="%s"] QLabel[role="count"] { color: %s; }') % (category, background, category, color)
    return css
