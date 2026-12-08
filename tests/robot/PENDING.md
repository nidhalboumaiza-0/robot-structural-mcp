# Pending Real-Robot Checks

Run on a Windows machine with **Autodesk Robot Structural Analysis** installed (close any interactive Robot window before running each script):

## 1. Static API Verification (`robotom_api.json(.gz)`)
- [ ] Generate or refresh the RobotOM API dump if needed: `.venv\Scripts\python.exe scripts\dump_robotom.py --gzip`
- [ ] Run API name audit: `.venv\Scripts\python.exe scripts\check_api_names.py`
  - Verify **zero unknown types or members** reported across `robot_structural_mcp/` and `tests/`.
  - Specifically confirm `IRobotLabelServer.Delete(IRobotLabelType, str)` exists (used by rollback in `domains/sections/write.py` and `domains/sections/materials.py`).
  - Confirm Phase 1 `# API: unverified` members against the real RobotOM assembly:
    - `IRobotProjectPreferences`: `GetActiveCode`, `SetActiveCode`, `Units`, `Materials`, `SectionsFound`
    - `IRobotCodeType`: `I_CT_STEEL_STRUCTURES`, `I_CT_STEEL_CONNECTIONS`, `I_CT_TIMBER_STRUCTURES`, `I_CT_RC_REAL_REINF`, `I_CT_RC_THEORETICAL_REINF`, `I_CT_FOUNDATIONS_DESIGN`, `I_CT_SNOW_WIND_LOADS`, `I_CT_SEISMIC_LOADS`, `I_CT_MOVING_LOADS`, `I_CT_CODE_COMBINATIONS`
    - `IRobotDatabaseType`: `I_DT_MATERIALS`
    - `IRobotUnitMngr`: `Get`, `Set`, `Refresh`
    - `IRobotUnitType`: `I_UT_STRUCTURE_DIMENSION`, `I_UT_SECTION_DIMENSION`, `I_UT_DISPLACEMENT`, `I_UT_FORCE`, `I_UT_MOMENT`, `I_UT_STRESS`, `I_UT_MASS`, `I_UT_TEMPERATURE`
    - `IRobotUnitData` / `IRobotUnitComplexData`: `Name`, `Name2`, `Precision`, `E`
    - `IRobotMaterialDatabase`: `Name`
    - `IRobotMaterialData`: `LX`, `RT`, `Kirchoff`, `LoadFromDBase`
    - `IRobotMaterialType`: `I_MT_CONCRETE`, `I_MT_STEEL`, `I_MT_TIMBER`, `I_MT_ALUMINIUM`, `I_MT_OTHER`
  - Confirm Phase 2A `# API: unverified` members against the real RobotOM assembly:
    - `IRobotNode`: `X` / `Y` / `Z` (writable setters)
    - `IRobotObjObject.Main.GetGeometry`, `IRobotGeoObject.Type`, `IRobotGeoObjectType.I_GOT_CONTOUR`, `IRobotGeoContour.Segments`, `IRobotGeoSegment.P1`
    - `IRobotGeoCoordinateSystem`: `I_GCS_LOCAL`, `I_GCS_GLOBAL`
    - `IRobotBarTensionCompression`: `I_BTC_NONE`, `I_BTC_TENSION`, `I_BTC_COMPRESSION`
    - `IRobotNodeServer`: `RigidLinks`, `CompatibleNodes`
    - `IRobotNodeRigidLinkServer`: `Count`, `Get`, `Set`, `Delete`
    - `IRobotNodeRigidLinkDef`: `Master`, `Slaves`, `LabelName`
    - `IRobotNodeRigidLinkData`: `UX`, `UY`, `UZ`, `RX`, `RY`, `RZ`
    - `IRobotNodeCompatibilityServer`: `Count`, `Get`, `Set`, `Delete`
    - `IRobotNodeCompatibilityDef`: `Main`, `Compatible`, `LabelName`
    - `IRobotNodeCompatibilityData`: `UX`, `UY`, `UZ`, `RX`, `RY`, `RZ`
  - Confirm Phase 2B + 2C `# API: unverified` members against the real RobotOM assembly:
    - `IRobotObjObject.Main.Attribs.Meshed`, `IRobotObjMesh.Params`, `IRobotMeshParams.SurfaceParams`
    - `IRobotMeshGenerationType.{I_MGT_ELEMENT_SIZE, I_MGT_AUTOMATIC}`, `IRobotMeshGeneration.{Type, ElementSize}`
    - `IRobotMeshMethodType.{I_MMT_DELAUNAY, I_MMT_COONS}`, `IRobotMeshMethod.Method`
    - `IRobotThicknessType.I_TT_ORTHOTROPIC`, `IRobotThicknessOrthoType.I_TOT_ONE_SIDED_UNIDIR_RIBS`, `IRobotThicknessOrthoDirType.{I_TODT_DIR_X, I_TODT_DIR_Y}`, `IRobotThicknessOrthoData.{H, HA, A, B}`
    - `IRobotPanelCalcModelFinElemType.{I_PCMFET_SHELL, I_PCMFET_PLATE, I_PCMFET_MEMBRANE}`, `IRobotPanelCalcModelLoadTransfer.{I_PCMLT_FEM, I_PCMLT_SIMPLIFIED_ONE_WAY}`, `IRobotPanelCalcModelDiaphragm.{I_PCMD_RIGID, I_PCMD_FLEXIBLE}`
    - `IRobotObjectStructuralType.{I_OST_WALL, I_OST_SLAB, I_OST_COLUMN, I_OST_BEAM}`
    - `IRobotBarTrapezoidaleRecordValues.I_BTRV_RELATIVE`
  - Confirm Phase 3 `# API: unverified` members against the real RobotOM assembly:
    - `IRobotBarSectionType.{I_BST_NS_I, I_BST_NS_BOX, I_BST_NS_TUBE, I_BST_NS_C, I_BST_NS_L, I_BST_NS_RECT}`
    - `IRobotBarSectionShapeType.{I_BSST_USER_I_BISYM, I_BSST_USER_BOX, I_BSST_USER_TUBE, I_BSST_USER_C_SHAPE, I_BSST_USER_L, I_BSST_RECT_FILLED, I_BSST_CONCR_BEAM_T, I_BSST_CONCR_BEAM_L, I_BSST_CONCR_COL_C, I_BSST_WOOD_RECT}`
    - `IRobotBarSectionData.CreateNonstd(0)`, `IRobotBarSectionData.CreateNonstd(1)`
    - `IRobotBarSectionNonstdDataValue.{I_BSNDV_I_*, I_BSNDV_BOX_*, I_BSNDV_TUBE_*, I_BSNDV_C_*, I_BSNDV_L_*, I_BSNDV_RECT_B, I_BSNDV_RECT_H}`
    - `IRobotBarSectionConcreteDataValue.{I_BSCDV_BEAM_BF, I_BSCDV_BEAM_HF, I_BSCDV_COL_DE}`
    - Optional read-back enrichment members in `IRobotBarSectionDataValue`: `I_BSDV_D, I_BSDV_BF, I_BSDV_TW, I_BSDV_TF, I_BSDV_VY, I_BSDV_VPY, I_BSDV_VZ, I_BSDV_VPZ, I_BSDV_WPLY, I_BSDV_WPLZ, I_BSDV_WEIGHT`
  - Confirm Phase 4 `# API: unverified` members against the real RobotOM assembly:
    - `IRobotNodeSupportData`: `KX`, `KY`, `KZ`, `HX`, `HY`, `HZ`, `Alpha`, `Beta`, `Gamma`, `SetOneDir`, `GetOneDir`
    - `IRobotNodeSupportFixingDirection`: `I_NSFD_UX`, `I_NSFD_UY`, `I_NSFD_UZ`, `I_NSFD_RX`, `I_NSFD_RY`, `I_NSFD_RZ`
    - `IRobotNodeSupportOneDirectionFixingType`: `I_NSODFT_NONE`, `I_NSODFT_PLUS`, `I_NSODFT_MINUS`
    - `IRobotObjPartMain.Edges`, `IRobotObjEdge.{HasLabel, GetLabelName, SetLabel, RemoveLabel}`
    - `IRobotThicknessData`: `ElasticFoundation`, `Uplift`; `IRobotThicknessUpliftType.{I_TUT_PLUS, I_TUT_MINUS}`

## 2. Live Robot Test Suite (`tests/robot/`)
- [ ] `.venv\Scripts\python.exe tests\robot\state_test.py`
- [ ] `.venv\Scripts\python.exe tests\robot\write_test.py`
- [ ] `.venv\Scripts\python.exe tests\robot\checks_test.py` (checks `32` read-only tools)
- [ ] `.venv\Scripts\python.exe tests\robot\design_test.py`
- [ ] `.venv\Scripts\python.exe tests\robot\deflection_test.py`
- [ ] `.venv\Scripts\python.exe tests\robot\panel_test.py`
- [ ] `.venv\Scripts\python.exe tests\robot\steel_project_test.py`
- [ ] `.venv\Scripts\python.exe tests\robot\backup_test.py`
- [ ] `.venv\Scripts\python.exe tests\robot\project_setup_test.py`
- [ ] `.venv\Scripts\python.exe tests\robot\geometry_edit_test.py`
- [ ] `.venv\Scripts\python.exe tests\robot\geometry_ops_test.py`
- [ ] `.venv\Scripts\python.exe tests\robot\generate_import_test.py`
- [ ] `.venv\Scripts\python.exe tests\robot\sections_test.py`
- [ ] `.venv\Scripts\python.exe tests\robot\supports_test.py`
