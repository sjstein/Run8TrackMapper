# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Run8IndustryEditor (onedir). Build with
build_industry_editor.ps1, which also adds the configs, guide and zip."""

a = Analysis(
    ['run8industryEditor.py'],
    # The editor finds these beside its own __file__, which is the bundle root.
    datas=[('industry_editor.html', '.'), ('vendor/leaflet', 'vendor/leaflet')],
    excludes=['folium', 'jinja2', 'branca', 'numpy', 'pandas', 'matplotlib',
              'tkinter', 'PIL', 'pytest', 'IPython'],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Run8IndustryEditor',
          console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name='Run8IndustryEditor')
