# Real-Robot Test-Day Checklist (`tests/robot/`)

## 0. Pre-Flight Setup (Before Running Anything)
1. **Close all interactive Autodesk Robot Structural Analysis windows** (these tests open and close their own headless/temporary Robot instance).
2. Ensure the Python `.venv` has the test dependencies (`mcp`, `pydantic`, `pythonnet`, optional `ezdxf`, `openpyxl`, `python-docx`, `Pillow`) and `Interop.RobotOM.dll` is discoverable (or set `$env:ROBOT_INTEROP_DLL`).
3. Create no uncommitted changes on the Robot laptop; run from repository root (`robot-mcp`).

---

## 1. Static API Verification & Member Confirmation (~1 min)
- [ ] **1.** `.venv\Scripts\python.exe scripts\dump_robotom.py --gzip` *(~30 s)* — refresh `docs/robotom_api.json.gz` from the installed `Interop.RobotOM.dll`.
- [ ] **2.** `.venv\Scripts\python.exe scripts\check_api_names.py` *(~10 s)* — verify zero unknown types or members across `robot_structural_mcp/` and `tests/`, and confirm `IRobotLabelServer.Delete(IRobotLabelType, str)`.

<details>
<summary>Full Unverified COM Member Checklist (# API: unverified across Phases 1–8B)</summary>

- **Phase 1**: `IRobotProjectPreferences.{GetActiveCode, SetActiveCode, Units, Materials, SectionsFound}`; `IRobotCodeType.*`; `IRobotDatabaseType.I_DT_MATERIALS`; `IRobotUnitMngr.{Get, Set, Refresh}`; `IRobotUnitType.*`; `IRobotUnitData.{Name, Precision, E}`; `IRobotUnitComplexData.Name2`; `IRobotMaterialDatabase.Name`; `IRobotMaterialData.{LX, RT, Kirchoff, LoadFromDBase}`; `IRobotMaterialType.*`
- **Phase 2A**: writable `IRobotNode.{X, Y, Z}`; `IRobotObjObject.Main.GetGeometry` / `IRobotGeoContour`; `IRobotGeoCoordinateSystem`; `IRobotBarTensionCompression`; `IRobotNodeServer.{RigidLinks, CompatibleNodes}` & `RigidLink*` / `Compatibility*`
- **Phase 2B/2C**: `IRobotObjObject.Main.Attribs.Meshed`, `IRobotObjMesh.Params`, `IRobotMesh*`; `IRobotThicknessType.I_TT_ORTHOTROPIC`, `IRobotThicknessOrtho*`; `IRobotPanelCalcModel*`; `IRobotObjectStructuralType`; `IRobotBarTrapezoidaleRecordValues.I_BTRV_RELATIVE`
- **Phase 3**: `IRobotBarSectionType.I_BST_NS_*`, `IRobotBarSectionShapeType.{I_BSST_USER_*, I_BSST_CONCR_BEAM_T/L, I_BSST_CONCR_COL_C, I_BSST_WOOD_RECT}`, `IRobotBarSectionData.CreateNonstd`, `IRobotBarSectionNonstdDataValue.*`, `IRobotBarSectionConcreteDataValue.{I_BSCDV_BEAM_BF, I_BSCDV_BEAM_HF, I_BSCDV_COL_DE}`, `IRobotBarSectionDataValue.{I_BSDV_D, I_BSDV_BF, I_BSDV_TW, I_BSDV_TF, I_BSDV_WPLY/Z, I_BSDV_WEIGHT}`
- **Phase 4**: `IRobotNodeSupportData.{KX..HZ, Alpha, Beta, Gamma, SetOneDir, GetOneDir}`, `IRobotNodeSupportFixingDirection.*`, `IRobotNodeSupportOneDirectionFixingType.*`, `IRobotObjPartMain.Edges`, `IRobotObjEdge.*`, `IRobotThicknessData.{ElasticFoundation, Uplift}`, `IRobotThicknessUpliftType.*`
- **Phase 5A/5B**: `IRobotCladdingData.{Type, Method}`, `IRobotCladdingType.*`, `IRobotCladdingMethod.*`, load record value enums (`I_BTRV_*`, `I_BMDRV_*`, `I_ICRV_*`, `I_3PRV_*`, `I_PRV_*`, `I_LOERV_*`, `I_L3DRV_*`, `I_NFIPRV_*`, `I_NDRV_*`), `IRobotLoadRecordType.I_LRT_*`, `IRobotCaseServer.{Get(-1), SnowWindEngine}`, `IRobotSnowWind*`
- **Phase 6A**: `IRobotModalAnalysisMassMatrixType.*`, `IRobotModalAnalysisParams.MassMatrix`, `IRobotCaseAnalizeType.{I_CAT_COMB, I_CAT_COMB_NONLINEAR}`, `IRobotBarBucklingServer.*`, `IRobotBarBucklingData.*`
- **Phase 6B**: `IRobotCaseAnalizeType.{I_CAT_DYNAMIC_SEISMIC, I_CAT_DYNAMIC_SPECTRAL}`, `IRobotSeismicAnalysis_EC8_*`, `IRobotSeismicAnalysis_RPA_2003_*`, `IRobotSeismicAnalysis_PS_92_2008_*`, `RobotGeoPoint3D`, `IRobotSpectralAnalysisSpectrum.Points`, `IRobotDynamicAnalysisExcitationDirection.{ModeCombination, DirectionCombination}`, `IRobotMassEccentricities.Set`, `IRobotCaseServer.CodeCombinations`, `CodeCombinations.{GenerationParams, Generate}`, `IRobotCodeCmbGenerationType.*`
- **Phase 7A/7B**: `IRobotComponentType.{I_CT_RESULT_QUERY_PARAMS, I_CT_RESULT_ROW_SET, I_CT_FE_RESULT_PARAMS}`, `IRobotResultQueryParams`, `IRobotResultRowSet.*`, `IRobotResultRow.*`, `IRobotResultParamType.*`, `IRobotExtremeValueType.*`, `IRobotBarSectionDataValue.{I_BSDV_AVY, I_BSDV_AVZ}`, `IRobotFeLayerType.*`, `IRobotObjLocalXDirDefinitionType.I_OLXDDT_VECTOR`, `IRobotObjPartMain.FiniteElems`, `IRobotAdvancedResultServer.Eigenvectors`, `IRobotNodeDisplacementServer.DynValue`
- **Phase 9A**: `IRobotViewType.I_VT_STANDARD`, `IRobotLayoutId.*`, `IRobotViewProjection.*`, `IRobotViewDiagram*`, `IRobotViewFeMapParams.Set`, `IRobotViewDisplay*`, `IRobotViewScreenCapture*`, `IRobotOutputFileFormat.*`
- **Phase 8A**: `IRobotAppKernel.GetExtension('RDimServer')`, `IRDimServerMode.I_DSM_STEEL`, `IRobotLabelType.I_LT_MEMBER_TYPE`, `IRDimMembDefData*`, `IRDimStream`, `IRDimGroup.*`, `IRDimCalcParam*`, `IRDimOptimParam.Optimization`, `IRDimAllRes.Get`, `IRDimDetailedRes.*`, `IRobotReinforceCalcMethods.*`, `IRobotBarResultServer.Reinforcement`, `IRobotProject.ConcrReinfEngine`

</details>

---

## 2. Ordered Live Robot Test Suite (24 scripts — Est. Total ~24 min)

Run sequentially. Keep Robot closed between scripts; close any unexpected modal prompt only after noting it.

1. [ ] `tests\robot\state_test.py` *(~60 s)* — COM connect/reconnect, startup grace, `non_interactive` dialog watch, single Robot instance.
2. [ ] `tests\robot\backup_test.py` *(~40 s)* — Automatic `.rtd` backup before writes and `robot_restore_backup` recovery.
3. [ ] `tests\robot\project_setup_test.py` *(~45 s)* — Active codes/units preferences, database + custom materials (`C25/30`, `S355`), `robot_get_project_info`.
4. [ ] `tests\robot\write_test.py` *(~45 s)* — Safe node/bar/load/combo writes, dry-run/apply/read-back, rollback on mid-write failure.
5. [ ] `tests\robot\panel_test.py` *(~45 s)* — Panel contours, thickness labels, meshing, FE calculation status.
6. [ ] `tests\robot\steel_project_test.py` *(~45 s)* — Steel frame creation, catalogue sections, calculation & forces.
7. [ ] `tests\robot\deflection_test.py` *(~45 s)* — Exact local-z bar deflections (`chord` vs `absolute`, `Gamma` rotation, `L/n`).
8. [ ] `tests\robot\design_test.py` *(~50 s)* — ACI 318-19 column/beam checks against live calculation + spectral signs.
9. [ ] `tests\robot\checks_test.py` *(~50 s)* — NEC-SE-DS drifts, P-Δ, base shear, irregularities + verifies `46` read-only tools & `8` `robot_check_*` tools.
10. [ ] `tests\robot\geometry_edit_test.py` *(~50 s)* — `robot_move_nodes`, `"pinned-pinned"` releases (`M_end = 0`, `M_mid = wL²/8`), offsets, rigid links.
11. [ ] `tests\robot\geometry_ops_test.py` *(~60 s)* — `copy`, `transform`, `divide_bars` (preserving reactions within `0.5%`), slab openings, walls from storeys.
12. [ ] `tests\robot\generate_import_test.py` *(~55 s)* — 3D frame generator (self-weight reaction within `1%`), DXF/CSV/XLSX geometry import.
13. [ ] `tests\robot\sections_test.py` *(~50 s)* — Custom steel/concrete T/L/circular/timber sections vs `engineering/section_props.py` (`<= 2%`), idempotent catalogue ranges.
14. [ ] `tests\robot\supports_test.py` *(~60 s)* — Spring `KZ` settlement (`F/k` within `1%`), 30° inclined roller reaction, Winkler slab (`q/Kz` within `5%`), support removal.
15. [ ] `tests\robot\loads_a_test.py` *(~55 s)* — Claddings (`24 kN` total reaction), point loads (`PL/4`), trapezoids (`6/12 kN`), settlement, hydrostatic (`γh²/2`).
16. [ ] `tests\robot\loads_b_test.py` *(~55 s)* — Load copy/scale (`×1.35`), G+0.3Q mass conversion vs modal mass, EN 1991 wind/snow, load audit.
17. [ ] `tests\robot\analysis_test.py` *(~60 s)* — Cantilever modal periods (`Iz` and `Iy` within `3%`), Euler buckling `Pcr`, P-Delta, `robot_check_model`.
18. [ ] `tests\robot\seismic_combos_test.py` *(~65 s)* — EC8 spectral X/Y base shear vs lateral-force hand formula (`<= 20%`), EC0 auto combinations (`1.35G+1.5Q`, `G+Q`).
19. [ ] `tests\robot\results_bulk_test.py` *(~75 s)* — `robot_query_results` >= 10,000 values across 100+ combos, `robot_get_envelope`, CSV/XLSX export.
20. [ ] `tests\robot\results_b_test.py` *(~70 s)* — Bar stresses (`Smax = M/Wel`), slab FE moments, wall cut integral `N`, monotonic cantilever mode shape.
21. [ ] `tests\robot\views_reports_test.py` *(~75 s)* — `robot_reset_view` (tables closed, 3D clean), `robot_capture_view` PNG, `PrintEngine` RTF, `robot_generate_report` DOCX.
22. [ ] `tests\robot\design_robot_test.py` *(~70 s)* — `RDimServer` steel bending ratio (`M_Ed/M_c,Rd`), IPE sizing, `ConcrReinfEngine` slab bottom As.
23. [ ] `tests\robot\ec2_ec8_footings_test.py` *(~70 s)* — `robot_check_ec2_members` vs Robot RC design (`<= 10%`), `robot_check_ec8_drifts`, `robot_design_footings` reaction sum.
24. [ ] **`tests\robot\final_scenario_test.py`** *(~120 s)* — **End-to-End Scenario 9.4**: build 2-bay 3-storey RC building with slabs, load (`G`, `Q`, Wind EN 1991, Seismic EC8), combinations, calculate, check (`EC2`, `EC8 drifts`, `footings`), capture views, generate report — **zero manual clicks**.

---

## 3. What to Paste Back After Test Day
Paste:
1. The stdout/stderr summary of `scripts\check_api_names.py` (every unknown member or type, if any).
2. The `CheckRecorder` summary lines (`X/Y correctas`) and failure tracebacks (if any) for each of scripts **1–24**.
3. For any script that fails on an `# API: unverified` COM member, include the exact line and COM exception string.
