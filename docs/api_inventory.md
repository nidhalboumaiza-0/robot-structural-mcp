# RobotOM API Inventory (from `docs/robotom_api.json`)

Generated from `docs/robotom_api.json` (Autodesk Robot Structural Analysis `37.0.2.10159`).

## 1. Backup and undo

Members of `IRobotProject` and `IRobotApplication`:
- **Save a copy without changing the current file path:** **Partly (via `SaveToFormat`).** `IRobotProject.Save()` overwrites the current `FileName`, and `IRobotProject.SaveAs(file_name)` changes the active project path to `file_name`. However, `IRobotProject.SaveToFormat(_file_format: IRobotProjectSaveFormat, _file_path: String) -> Boolean` accepts `IRobotProjectSaveFormat.I_PSF_RTD` (`0`) and `I_PSF_RTD_NORESULTS` (`1`) (plus `DXF`, `DWG`, `STR`, etc.), which can export a `.rtd` file to another path (without a dedicated `SaveCopy`/`Backup` method).
- **Undo API:** **No.** Neither `IRobotProject` nor `IRobotApplication` exposes any `Undo`/`Redo` method or history stack.

### `IRobotProject` (interface)
**Properties:**
- `ActiveModel: IRobotActiveModelType` (get, set)
- `AxisMngr: RobotStructuralAxisGridMngr` (get)
- `Backgrounds: RobotBackgroundServer` (get)
- `CalcEngine: RobotCalcEngine` (get)
- `ComponentMngr: RobotProjectComponentMngr` (get)
- `ConcrReinfEngine: RConcrCalcEngine` (get)
- `Connections: RJointConnectionServer` (get)
- `DimServer: RDimServer` (get)
- `ExtFileName: String` (get)
- `ExtFileParams: Object` (get)
- `FileInsertParams: RobotFileInsertParams` (get)
- `FileName: String` (get)
- `IsActive: Int32` (get)
- `Name: String` (get)
- `Preferences: RobotProjectPreferences` (get)
- `PrintEngine: RobotPrintEngine` (get)
- `Structure: RobotStructure` (get)
- `Type: IRobotProjectType` (get)
- `UniqueId: String` (get)
- `ViewMngr: RobotViewMngr` (get)
**Methods:**
- `Close() -> Void`
- `InsertExtFile(_file_path: String, _file_format: IRobotExternalFileFormat, _ignore_warnings: Boolean, _only_geometry: Boolean) -> Boolean`
- `New(pt: IRobotProjectType) -> Void`
- `NewFromTemplate(tmpl_file: String) -> Void`
- `Open(file_name: String) -> Void`
- `OpenExtFile(file_path: String, format: IRobotExternalFileFormat, ignore_warnings: Int32) -> Int32`
- `ReadExtFileParams(file_path: String, file_format: IRobotExternalFileFormat) -> Int32`
- `Save() -> Void`
- `SaveAs(file_name: String) -> Void`
- `SaveAsExtFile(file_path: String, format: IRobotExternalFileFormat) -> Void`
- `SaveToFormat(_file_format: IRobotProjectSaveFormat, _file_path: String) -> Boolean`

### `IRobotApplication` (interface)
**Properties:**
- `CmpntFactory: RobotComponentFactory` (get)
- `Interactive: Int32` (get, set)
- `Is360: Boolean` (get)
- `Kernel: RobotAppKernel` (get)
- `Preferences: RobotPreferences` (get)
- `ProgramVersion: String` (get)
- `Project: RobotProject` (get)
- `UserControl: Boolean` (get, set)
- `Version: Double` (get)
- `Visible: Int32` (get, set)
- `Window: RobotWindow` (get)
**Methods:**
- `LicenseCheckEntitlement(_entitlement: IRobotLicenseEntitlement) -> IRobotLicenseEntitlementStatus`
- `Quit(quit_option: IRobotQuitOption) -> Void`

### `IRobotProjectSaveFormat` (enum)
- `I_PSF_RTD = 0`
- `I_PSF_RTD_NORESULTS = 1`
- `I_PSF_STR = 2`
- `I_PSF_DXF = 3`
- `I_PSF_DXF_V14 = 4`
- `I_PSF_DWG = 5`
- `I_PSF_ANF = 6`
- `I_PSF_WRL = 7`
- `I_PSF_S = 8`
- `I_PSF_SAT = 9`
- `I_PSF_STP_CIM = 10`
- `I_PSF_STP_DSTV = 11`

### `IRobotExternalFileFormat` (enum)
- `I_EFF_STR = 1`
- `I_EFF_DXF = 2`

**Feasible via API: partly**

## 2. Deflections

`IRobotBarResultServer.Deflections` returns `RobotBarDeflectionServer` (`IRobotBarDeflectionServer`).
- **Deflection at position `x` along the bar:** **Yes.** `Value(bar_num: Int32, case_num: Int32, pos: Double) -> RobotBarDeflectionData` (and `ValueEx`, `DynValue`, `DynCombValue`, plus `MaxValue`, `MaxValueEx`, `DynMaxValue`, `DynCombMaxValue`) returns `RobotBarDeflectionData` (`IRobotBarDeflectionData`) with `UX`, `UY`, `UZ`, `PosUX`, `PosUY`, `PosUZ`.

### `IRobotBarResultServer` (interface)
**Properties:**
- `Buckling: RobotBarBucklingServer` (get)
- `Deflections: RobotBarDeflectionServer` (get)
- `Displacements: RobotBarDisplacementServer` (get)
- `Forces: RobotBarForceServer` (get)
- `Stresses: RobotBarStressServer` (get)
**Methods:**
- `GeoImperfections(_bar: Int32) -> RobotBarDeflectionData`

### `IRobotBarDeflectionServer` (interface)
**Methods:**
- `DynCombMaxValue(bar_num: Int32, case_num: Int32, cmb: IRobotModeCombinationType) -> RobotBarDeflectionData`
- `DynCombValue(bar_num: Int32, case_num: Int32, pos: Double, cmb: IRobotModeCombinationType) -> RobotBarDeflectionData`
- `DynMaxValue(bar_num: Int32, case_num: Int32, mode_num: Int32) -> RobotBarDeflectionData`
- `DynValue(bar_num: Int32, case_num: Int32, mode_num: Int32, pos: Double) -> RobotBarDeflectionData`
- `MaxValue(bar_num: Int32, case_num: Int32) -> RobotBarDeflectionData`
- `MaxValueEx(bar_num: Int32, case_num: Int32, case_cmpnt: Int32) -> RobotBarDeflectionData`
- `Value(bar_num: Int32, case_num: Int32, pos: Double) -> RobotBarDeflectionData`
- `ValueEx(bar_num: Int32, case_num: Int32, case_cmpnt: Int32, pos: Double) -> RobotBarDeflectionData`

### `IRobotBarDeflectionData` (interface)
**Properties:**
- `PosUX: Double` (get)
- `PosUY: Double` (get)
- `PosUZ: Double` (get)
- `UX: Double` (get)
- `UY: Double` (get)
- `UZ: Double` (get)

**Feasible via API: yes**

## 3. Bar properties

Releases, offsets, Gamma angle (`IRobotBar.Gamma`), elastic ground (`IRobotBarElasticGroundData`), cables (`IRobotBarCableData`), tension/compression-only (`IRobotBar.TensionCompression`), and member/label types (`IRobotLabelType`, `IRDimMemberType`).

### `IRobotLabelType` (enum)
- `I_LT_SUPPORT = 0`
- `I_LT_NODE_SUPPORT = 0`
- `I_LT_NODE_RELEASE = 1`
- `I_LT_NODE_COMPATIBILITY = 2`
- `I_LT_BAR_SECTION = 3`
- `I_LT_BAR_RELEASE = 4`
- `I_LT_BAR_OFFSET = 5`
- `I_LT_BAR_CABLE = 6`
- `I_LT_BAREND_BRACKET = 7`
- `I_LT_MATERIAL = 8`
- `I_LT_BAR_MATERIAL = 8`
- `I_LT_EDGE_SUPPORT = 10`
- `I_LT_PANEL_THICKNESS = 11`
- `I_LT_PANEL_REINFORCEMENT = 12`
- `I_LT_LINEAR_RELEASE = 13`
- `I_LT_BAR_ELASTIC_GROUND = 14`
- `I_LT_NODE_RIGID_LINK = 15`
- `I_LT_MEMBER_TYPE = 16`
- `I_LT_VEHICLE = 17`
- `I_LT_SOLID_PROPERTIES = 18`
- `I_LT_BAR_GEO_IMPERFECTIONS = 19`
- `I_LT_BAR_NONLINEAR_HINGE = 20`
- `I_LT_CLADDING = 21`
- `I_LT_PANEL_CALC_MODEL = 22`
- `I_LT_MEMBER_REINFORCEMENT_PARAMS = 25`
- `I_LT_COUNT = 26`
- `I_LT_UNKNOWN = -1`

### `IRobotBar` (interface)
**Properties:**
- `AnalyzeTTMethod: Boolean` (get, set)
- `Elements: IRobotCollection` (get)
- `End: RobotBarEnd` (get)
- `EndNode: Int32` (get, set)
- `Gamma: Double` (get, set)
- `InactiveBar: Boolean` (get, set)
- `IsSuperBar: Boolean` (get)
- `Length: Double` (get)
- `Name: String` (get)
- `NameTemplate: String` (get, set)
- `Number: Int32` (get)
- `ReversedOffset: Boolean` (get, set)
- `ReversedRelease: Boolean` (get, set)
- `ReversedSection: Boolean` (get, set)
- `ShearForces: Boolean` (get, set)
- `Start: RobotBarEnd` (get)
- `StartNode: Int32` (get, set)
- `StructuralType: IRobotObjectStructuralType` (get, set)
- `TensionCompression: IRobotBarTensionCompression` (get, set)
- `TrussBar: Boolean` (get, set)
- `UniqueId: Int32` (get)
- `UserId: Int32` (get, set)
**Methods:**
- `CalcGamma(_local_Z_x: Double, _local_Z_y: Double, _local_Z_z: Double) -> Double`
- `ChangeOrientation() -> Void`
- `GetElemsData(_ret_data: RobotBarElementDataSet) -> Void`
- `GetLCS(_x: RobotGeoPoint3D, _y: RobotGeoPoint3D, _z: RobotGeoPoint3D) -> Void`
- `GetLabel(lab_type: IRobotLabelType) -> IRobotLabel`
- `GetLabelName(lab_type: IRobotLabelType) -> String`
- `GetLabels() -> IRobotCollection`
- `GetLocalMtx(_m00: Double&, _m01: Double&, _m02: Double&, _m10: Double&, _m11: Double&, _m12: Double&, _m20: Double&, _m21: Double&, _m22: Double&) -> Void`
- `GetSimpleBars() -> RobotSelection`
- `HasLabel(lab_type: IRobotLabelType) -> Int32`
- `RemoveLabel(lab_type: IRobotLabelType) -> Void`
- `SetLabel(lab_type: IRobotLabelType, lab_name: String) -> Void`
- `SetOffset(_offset_name: String, _reverse: Boolean) -> Void`
- `SetOrientation(_dir: IRobotGeoCoordinateAxisSense) -> Void`
- `SetSection(_section_name: String, _reverse: Boolean) -> Void`

### `IRobotBarReleaseData` (interface)
**Properties:**
- `EndNode: RobotBarEndReleaseData` (get, set)
- `StartNode: RobotBarEndReleaseData` (get, set)

### `IRobotBarEndReleaseData` (interface)
**Properties:**
- `AX: Double` (get, set)
- `AY: Double` (get, set)
- `AZ: Double` (get, set)
- `BX: Double` (get, set)
- `BY: Double` (get, set)
- `BZ: Double` (get, set)
- `HX: Double` (get, set)
- `HY: Double` (get, set)
- `HZ: Double` (get, set)
- `KX: Double` (get, set)
- `KY: Double` (get, set)
- `KZ: Double` (get, set)
- `NonlinearModel: RobotNonlinearLinkMngr` (get)
- `RX: IRobotBarEndReleaseValue` (get, set)
- `RY: IRobotBarEndReleaseValue` (get, set)
- `RZ: IRobotBarEndReleaseValue` (get, set)
- `UX: IRobotBarEndReleaseValue` (get, set)
- `UY: IRobotBarEndReleaseValue` (get, set)
- `UZ: IRobotBarEndReleaseValue` (get, set)

### `IRobotBarEndReleaseValue` (enum)
- `I_BERV_NONE = 0`
- `I_BERV_STD = 1`
- `I_BERV_FIXED = 1`
- `I_BERV_PLUS = 2`
- `I_BERV_MINUS = 3`
- `I_BERV_ELASTIC = 4`
- `I_BERV_ELASTIC_PLUS = 5`
- `I_BERV_ELASTIC_MINUS = 6`
- `I_BERV_NONLINEAR = 7`
- `I_BERV_ELASTIC_REDUCED = 8`
- `I_BERV_ELASTIC_REDUCED_PLUS = 9`
- `I_BERV_ELASTIC_REDUCED_MINUS = 10`

### `IRobotBarOffsetData` (interface)
**Properties:**
- `AxisOffset: IRobotBarOffsetAutoPosition` (get, set)
- `CoordinateSystem: IRobotGeoCoordinateSystem` (get, set)
- `End: RobotBarEndOffsetData` (get)
- `ObjectNumber: Int32` (get, set)
- `Position: IRobotBarOffsetAutoPosition` (get, set)
- `Start: RobotBarEndOffsetData` (get)

### `IRobotBarEndOffsetData` (interface)
**Properties:**
- `MemberLength: IRobotBarOffsetMemberLength` (get, set)
- `UX: Double` (get, set)
- `UY: Double` (get, set)
- `UZ: Double` (get, set)

### `IRobotBarElasticGroundData` (interface)
**Properties:**
- `HX: Double` (get, set)
- `KY: Double` (get, set)
- `KZ: Double` (get, set)
**Methods:**
- `GetOneDir(_uplift_dir: IRobotUpliftDirection) -> IRobotUpliftSense`
- `SetOneDir(_uplift_dir: IRobotUpliftDirection, _uplift_type: IRobotUpliftSense) -> Void`

### `IRobotBarCableData` (interface)
**Properties:**
- `AssemblingParam: IRobotBarCableAssemblingParamType` (get, set)
- `AssemblingParamValue: Double` (get, set)
- `MaterialName: String` (get, set)
- `SectionAX: Double` (get, set)

### `IRobotBarCableAssemblingParamType` (enum)
- `I_BCAPT_STRESSES_SIGMA = 1`
- `I_BCAPT_FORCE_FO = 2`
- `I_BCAPT_LENGTH_L = 3`
- `I_BCAPT_ELONGATION_DL_RELATIVE = 4`
- `I_BCAPT_ELONGATION_DL = 5`

### `IRDimMemberType` (interface)
**Properties:**
- `Data: Object` (get)
- `MaterialType: IRDimMembDefMatType` (get, set)
- `Name: String` (get)
- `Type: IRobotLabelType` (get)
- `UniqueId: Int32` (get)
- `UserId: Int32` (get, set)

**Feasible via API: yes**

## 4. Geometry editing

`IRobotStructureEditTools` (exposed via `IRobotStructure` / `RobotStructureEditTools`) provides `DivideBar`, `SelMirror`, `SelRotate`, `SelScale`, `SelTranslate`, `TranslateBar`, and `TranslateNode` (no `Intersect` method on `IRobotStructureEditTools`). Selection-based geometry operations use `IRobotSelection` and `IRobotSelectionFactory`.

### `IRobotStructureEditTools` (interface)
**Methods:**
- `DivideBar(_bar_number: Int32, _div_points: RobotValuesArray, _relative: Boolean) -> IRobotNumbersArray`
- `SelMirror(_p0x: Double, _p0y: Double, _p0z: Double, _p1x: Double, _p1y: Double, _p1z: Double, _p2x: Double, _p2y: Double, _p2z: Double, _options: IRobotTranslateOptions, _repetitions: Int32) -> Void`
- `SelRotate(_p0x: Double, _p0y: Double, _p0z: Double, _p1x: Double, _p1y: Double, _p1z: Double, _angle: Double, _options: IRobotTranslateOptions, _repetitions: Int32) -> Void`
- `SelScale(_p0x: Double, _p0y: Double, _p0z: Double, _factor: Double, _options: IRobotTranslateOptions, _repetitions: Int32) -> Void`
- `SelTranslate(_dx: Double, _dy: Double, _dz: Double, _options: IRobotTranslateOptions, _repetitions: Int32) -> Void`
- `TranslateBar(_bar_number: Int32, _dx: Double, _dy: Double, _dz: Double, _trans_option: IRobotTranslateOptions, _repetitions: Int32) -> IRobotNumbersArray`
- `TranslateNode(_node_number: Int32, _dx: Double, _dy: Double, _dz: Double, _trans_option: IRobotTranslateOptions, _repetitions: Int32) -> IRobotNumbersArray`

### `IRobotStructure` (interface)
**Properties:**
- `Bars: RobotBarServer` (get)
- `Cases: RobotCaseServer` (get)
- `CoreWalls: RobotCoreWallMngr` (get)
- `Edit: RobotStructureEditTools` (get)
- `ExtParams: RobotParamServer` (get)
- `FiniteElems: RobotFiniteElementServer` (get)
- `GroupObjects: RobotGroupObjectServer` (get)
- `Groups: RobotGroupServer` (get)
- `IsCalcModelGenerated: Boolean` (get)
- `Labels: RobotLabelServer` (get)
- `Nodes: RobotNodeServer` (get)
- `Objects: RobotObjObjectServer` (get)
- `QuantitySurvey: RobotStructureQuantitySurvey` (get)
- `Results: RobotResultServer` (get)
- `ResultsFreeze: Boolean` (get, set)
- `Selections: RobotSelectionFactory` (get)
- `Storeys: RobotStoreyMngr` (get)
- `Type: IRobotProjectType` (get)
**Methods:**
- `ApplyCache(_struct_cache: RobotStructureCache) -> RobotStructureApplyInfo`
- `BeginMultiOperation() -> Void`
- `Clear() -> Void`
- `CreateCache() -> RobotStructureCache`
- `EndMultiOperation() -> Void`
- `ExportXml(_input_xml: String, _output_xml: String) -> Void`
- `Merge(_data: RobotStructureMergeData, _params: Object) -> Void`

### `IRobotSelection` (interface)
**Properties:**
- `Count: Int32` (get)
- `Type: IRobotObjectType` (get)
**Methods:**
- `Add(sel: RobotSelection) -> Void`
- `AddOne(_obj_num: Int32) -> Void`
- `AddText(_sel_text: String) -> Void`
- `And(sel: RobotSelection) -> Void`
- `AndText(_sel_text: String) -> Void`
- `Clear() -> Void`
- `Contains(_obj_num: Int32) -> Boolean`
- `Exclude(sel: RobotSelection) -> Void`
- `ExcludeOne(_obj_num: Int32) -> Void`
- `ExcludeText(_sel_text: String) -> Void`
- `FromText(sel_text: String) -> Void`
- `Get(_idx: Int32) -> Int32`
- `ToText() -> String`

### `IRobotSelectionFactory` (interface)
**Methods:**
- `Create(object_type: IRobotObjectType) -> RobotSelection`
- `CreateByLabel(_obj_type: IRobotObjectType, _label_type: IRobotLabelType, _label_name: String) -> RobotSelection`
- `CreateByStorey(_obj_type: IRobotObjectType, _storey: String) -> RobotSelection`
- `CreateEdgeSelection() -> RobotObjEdgeSelection`
- `CreateFull(obj_type: IRobotObjectType) -> RobotSelection`
- `CreateMulti() -> RobotMultiSelection`
- `CreatePredefined(predefined_sel: IRobotPredefinedSelection) -> RobotSelection`
- `Get(obj_type: IRobotObjectType) -> RobotSelection`

### `IRobotSelectionType` (enum)
- `I_ST_NODE = 0`
- `I_ST_BAR = 1`
- `I_ST_CASE = 2`
- `I_ST_FAMILY = 3`
- `I_ST_PANEL = 4`
- `I_ST_FINITE_ELEMENT = 5`
- `I_ST_GEOMETRY = 6`

### `IRobotPredefinedSelection` (enum)
- `I_PS_CASE_SIMPLE_CASES = 2`
- `I_PS_CASE_COMBINATIONS = 3`
- `I_PS_CASE_CODE_COMBINATIONS = 4`
- `I_PS_NODE_USER_NODES = 21`
- `I_PS_NODE_CALC_NODES = 22`
- `I_PS_NODE_SUPPORTED = 23`
- `I_PS_BAR_INACTIVE = 31`

### `IRobotObjEdgeSelection` (interface)
**Properties:**
- `Count: Int32` (get)
**Methods:**
- `FromText(_sel_text: String) -> Void`
- `Get(_idx: Int32, _obj_num: Int32&, _edge_idx: Int32&) -> Void`
- `ToText() -> String`

**Feasible via API: partly**

## 5. Loads

All `IRobotLoadRecordType` members, base load record interfaces (`IRobotLoadRecord`, `IRobotLoadRecord2`, `IRobotLoadRecordCommon`, `IRobotLoadRecordMngr`), plus record interfaces for trapezoidal (`IRobotLoadRecordBarTrapezoidal`), point/3-point (`IRobotLoadRecordIn3Points`), thermal (`IRobotLoadRecordThermalIn3Points`), in contour (`IRobotLoadRecordInContour`), linear on edges (`IRobotLoadRecordLinear`, `IRobotLoadRecordLinear3D`), self-weight (`IRobotLoadRecordDead`), and load-to-mass conversion (`IRobotMassActivationRecordValues`, `IRobotLoadRecordType.I_LRT_MASS_ACTIVATION` / `I_LRT_NODE_SETTLEMENT` / `I_LRT_BAR_FORCE_CONCENTRATE`).

### `IRobotLoadRecordType` (enum)
- `I_LRT_NODE_FORCE = 0`
- `I_LRT_NODE_DISPLACEMENT = 1`
- `I_LRT_BAR_DILATATION = 2`
- `I_LRT_BAR_FORCE_CONCENTRATED = 3`
- `I_LRT_BAR_MOMENT_DISTRIBUTED = 4`
- `I_LRT_BAR_UNIFORM = 5`
- `I_LRT_BAR_TRAPEZOIDALE = 6`
- `I_LRT_BAR_DEAD = 7`
- `I_LRT_DEAD = 7`
- `I_LRT_THERMAL = 8`
- `I_LRT_BAR_THERMAL = 8`
- `I_LRT_NODE_VELOCITY = 10`
- `I_LRT_NODE_ACCELERATION = 11`
- `I_LRT_LINEAR_3D = 19`
- `I_LRT_NODE_AUXILIARY = 20`
- `I_LRT_LINEAR = 21`
- `I_LRT_IN_3_POINTS = 22`
- `I_LRT_POINT_AUXILIARY = 23`
- `I_LRT_NODE_FORCE_IN_POINT = 23`
- `I_LRT_PRESSURE = 24`
- `I_LRT_THERMAL_IN_3_POINTS = 25`
- `I_LRT_UNIFORM = 26`
- `I_LRT_IN_CONTOUR = 28`
- `I_LRT_NODE_FORCE_MASS = 30`
- `I_LRT_BAR_FORCE_CONCENTRATED_MASS = 33`
- `I_LRT_BAR_UNIFORM_MASS = 35`
- `I_LRT_BAR_TRAPEZOIDALE_MASS = 36`
- `I_LRT_MASS_ACTIVATION = 39`
- `I_LRT_SPECTRUM_VALUE = 40`
- `I_LRT_MOBILE_POINT_FORCE = 53`
- `I_LRT_MOBILE_DISTRIBUTED = 55`
- `I_LRT_LINEAR_ON_EDGES = 69`
- `I_LRT_SURFACE_ON_OBJECT = 70`

### `IRobotLoadRecordMngr` (interface)
**Properties:**
- `Count: Int32` (get)
**Methods:**
- `Create(_load_type: IRobotLoadRecordType) -> IRobotLoadRecord`
- `Delete(record_index: Int32) -> Void`
- `Get(record_index: Int32) -> IRobotLoadRecord`
- `New(record_type: IRobotLoadRecordType) -> Int32`

### `IRobotLoadRecord` (interface)
**Properties:**
- `Description: String` (get, set)
- `ObjectType: IRobotObjectType` (get, set)
- `Objects: RobotSelection` (get)
- `Type: IRobotLoadRecordType` (get)
**Methods:**
- `GetValue(val_id: Int16) -> Double`
- `SetValue(val_id: Int16, val: Double) -> Void`

### `IRobotLoadRecord2` (interface)
**Properties:**
- `Description: String` (get, set)
- `ObjectType: IRobotObjectType` (get, set)
- `Objects: RobotSelection` (get)
- `Type: IRobotLoadRecordType` (get)
- `UniqueId: Int32` (get)
- `UserId: Int32` (get, set)
**Methods:**
- `GetGeoLimits() -> RobotGeoLayer`
- `GetValue(val_id: Int16) -> Double`
- `SetGeoLimits(layer_def: RobotGeoLayer) -> Boolean`
- `SetValue(val_id: Int16, val: Double) -> Void`

### `IRobotLoadRecordCommon` (interface)
**Properties:**
- `IsAutoGenerated: Boolean` (get)

### `IRobotLoadRecordBarTrapezoidal` (interface)
**Properties:**
- `Description: String` (get, set)
- `ObjectType: IRobotObjectType` (get, set)
- `Objects: RobotSelection` (get)
- `PointCount: Int32` (get, set)
- `Type: IRobotLoadRecordType` (get)
- `UniqueId: Int32` (get)
- `UserId: Int32` (get, set)
**Methods:**
- `GetGeoLimits() -> RobotGeoLayer`
- `GetPoint(_pt_idx: Int32, _px: Double&, _py: Double&, _pz: Double&, _x: Double&) -> Void`
- `GetValue(val_id: Int16) -> Double`
- `SetGeoLimits(layer_def: RobotGeoLayer) -> Boolean`
- `SetPoint(_pt_idx: Int32, _px: Double, _py: Double, _pz: Double, _x: Double) -> Void`
- `SetValue(val_id: Int16, val: Double) -> Void`

### `IRobotLoadRecordIn3Points` (interface)
**Properties:**
- `Description: String` (get, set)
- `ObjectType: IRobotObjectType` (get, set)
- `Objects: RobotSelection` (get)
- `Type: IRobotLoadRecordType` (get)
- `UniqueId: Int32` (get)
- `UserId: Int32` (get, set)
**Methods:**
- `GetGeoLimits() -> RobotGeoLayer`
- `GetPoint(which_point: Int32, _x: Double&, _y: Double&, _z: Double&) -> Int32`
- `GetValue(val_id: Int16) -> Double`
- `SetGeoLimits(layer_def: RobotGeoLayer) -> Boolean`
- `SetPoint(which_point: Int32, _x: Double, _y: Double, _z: Double) -> Void`
- `SetValue(val_id: Int16, val: Double) -> Void`

### `IRobotLoadRecordThermalIn3Points` (interface)
**Properties:**
- `Description: String` (get, set)
- `ObjectType: IRobotObjectType` (get, set)
- `Objects: RobotSelection` (get)
- `Type: IRobotLoadRecordType` (get)
- `UniqueId: Int32` (get)
- `UserId: Int32` (get, set)
**Methods:**
- `GetGeoLimits() -> RobotGeoLayer`
- `GetPoint(which_point: Int32, _x: Double&, _y: Double&, _z: Double&) -> Int32`
- `GetValue(val_id: Int16) -> Double`
- `SetGeoLimits(layer_def: RobotGeoLayer) -> Boolean`
- `SetPoint(which_point: Int32, _x: Double, _y: Double, _z: Double) -> Void`
- `SetValue(val_id: Int16, val: Double) -> Void`

### `IRobotLoadRecordInContour` (interface)
**Properties:**
- `Description: String` (get, set)
- `ObjectType: IRobotObjectType` (get, set)
- `Objects: RobotSelection` (get)
- `Type: IRobotLoadRecordType` (get)
- `UniqueId: Int32` (get)
- `UserId: Int32` (get, set)
**Methods:**
- `GetContourPoint(which_point: Int32, _x: Double&, _y: Double&, _z: Double&) -> Void`
- `GetGeoLimits() -> RobotGeoLayer`
- `GetPoint(which_point: Int32, _x: Double&, _y: Double&, _z: Double&) -> Int32`
- `GetValue(val_id: Int16) -> Double`
- `GetVector(vx: Double&, vy: Double&, vz: Double&) -> Void`
- `SetContourPoint(which_point: Int32, _x: Double, _y: Double, _z: Double) -> Void`
- `SetGeoLimits(layer_def: RobotGeoLayer) -> Boolean`
- `SetPoint(which_point: Int32, _x: Double, _y: Double, _z: Double) -> Void`
- `SetValue(val_id: Int16, val: Double) -> Void`
- `SetVector(vx: Double, vy: Double, vz: Double) -> Void`

### `IRobotLoadRecordLinear` (interface)
**Properties:**
- `Description: String` (get, set)
- `ObjectType: IRobotObjectType` (get, set)
- `Objects: RobotSelection` (get)
- `Type: IRobotLoadRecordType` (get)
- `UniqueId: Int32` (get)
- `UserId: Int32` (get, set)
**Methods:**
- `GetPoint(which_point: Int32, _x: Double&, _y: Double&, _z: Double&) -> Void`
- `GetValue(val_id: Int16) -> Double`
- `SetPoint(which_point: Int32, _x: Double, _y: Double, _z: Double) -> Void`
- `SetValue(val_id: Int16, val: Double) -> Void`

### `IRobotLoadRecordLinear3D` (interface)
**Properties:**
- `Description: String` (get, set)
- `ObjectType: IRobotObjectType` (get, set)
- `Objects: RobotSelection` (get)
- `Type: IRobotLoadRecordType` (get)
- `UniqueId: Int32` (get)
- `UserId: Int32` (get, set)
**Methods:**
- `GetPoint(which_point: Int32, _x: Double&, _y: Double&, _z: Double&) -> Void`
- `GetValue(val_id: Int16) -> Double`
- `SetPoint(which_point: Int32, _x: Double, _y: Double, _z: Double) -> Void`
- `SetValue(val_id: Int16, val: Double) -> Void`

### `IRobotLoadRecordDead` (interface)
**Properties:**
- `Description: String` (get, set)
- `FiniteElems: String` (get, set)
- `ObjectType: IRobotObjectType` (get, set)
- `Objects: RobotSelection` (get)
- `Type: IRobotLoadRecordType` (get)
- `UniqueId: Int32` (get)
- `UserId: Int32` (get, set)
**Methods:**
- `GetGeoLimits() -> RobotGeoLayer`
- `GetValue(val_id: Int16) -> Double`
- `SetGeoLimits(layer_def: RobotGeoLayer) -> Boolean`
- `SetValue(val_id: Int16, val: Double) -> Void`

### `IRobotBarForceConcentrateRecordValues` (enum)
- `I_BFCRV_FX = 0`
- `I_BFCRV_FY = 1`
- `I_BFCRV_FZ = 2`
- `I_BFCRV_CX = 3`
- `I_BFCRV_CY = 4`
- `I_BFCRV_CZ = 5`
- `I_BFCRV_X = 6`
- `I_BFCRV_ALPHA = 8`
- `I_BFCRV_BETA = 9`
- `I_BFCRV_GAMMA = 10`
- `I_BFCRV_LOC = 11`
- `I_BFCRV_GENERATE_CALC_NODE = 12`
- `I_BFCRV_REL = 13`
- `I_BFCRV_OFFSET_Y = 21`
- `I_BFCRV_OFFSET_Z = 22`

### `IRobotThermalRecordValues` (enum)
- `I_TRV_T_1 = 0`
- `I_TRV_GRADIENT_1 = 2`
- `I_TRV_T_2 = 3`
- `I_TRV_GRADIENT_2 = 5`
- `I_TRV_T_3 = 6`
- `I_TRV_GRADIENT_3 = 8`

### `IRobotMassActivationRecordValues` (enum)
- `I_MARV_INPUT_DIR_X = 0`
- `I_MARV_INPUT_DIR_Y = 1`
- `I_MARV_INPUT_DIR_Z = 2`
- `I_MARV_FACTOR = 3`
- `I_MARV_CASE_NUM = 4`
- `I_MARV_ACTIVATION_DIR = 6`
- `I_MARV_SIGN = 7`

**Feasible via API: yes**

## 6. Analysis

Modal (`IRobotModalAnalysisParams`), spectral (`IRobotSpectralAnalysisParams`), seismic (`IRobotSeismicAnalysis_EC8_Params`, `IRobotSeismicAnalysis_RPA_2003_Params`, `IRobotSeismicAnalysis_PS_92_2008_Params`), P-Delta & nonlinear (`IRobotNonlinearAnalysisParams`), buckling (`IRobotBucklingAnalysisParams`), and code combinations (`IRobotCodeCmbActionServer`, `IRobotCodeCmbCombs`, `IRobotCodeCmbGenerationParams`, `IRobotCodeCmbRegulations`).

### `IRobotModalAnalysisParams` (interface)
**Properties:**
- `Acceleration: Double` (get, set)
- `Base: RobotModalAnalysisBase` (get)
- `Damping: Double` (get, set)
- `DisregardDensity: Boolean` (get, set)
- `IncludeDampingInCalculations: Boolean` (get, set)
- `IterationsCount: Int32` (get, set)
- `Limits: IRobotModalAnalysisLimits` (get)
- `MassEccentricities: RobotMassEccentricities` (get)
- `MassMatrix: IRobotModalAnalysisMassMatrixType` (get, set)
- `MassParticipation: Double` (get, set)
- `Method: IRobotModalAnalysisAlgorithm` (get, set)
- `Mode: IRobotModalAnalysisMode` (get, set)
- `ModesCount: Int32` (get, set)
- `Shifts: RobotModalAnalysisShifts` (get)
- `SturmVerification: Boolean` (get, set)
- `Tolerance: Double` (get, set)

### `IRobotModalAnalysisAlgorithm` (enum)
- `I_MAA_BLOCK_SUBSPACE_ITERATION = 0`
- `I_MAA_SUBSPACE_ITERATION = 1`
- `I_MAA_LANCZOS = 2`
- `I_MAA_BASE_REDUCTION = 3`
- `I_MAA_PCG_RITZ = 4`
- `I_MAA_PCG = 5`

### `IRobotNonlinearAnalysisParams` (interface)
**Properties:**
- `Algorithm: IRobotNonlinearAnalysisAlgorithmType` (get, set)
- `DegreeOfFreedom: IRobotDegreeOfFreedom` (get, set)
- `DisplacementsRelativeCodeTolerance: Double` (get, set)
- `IncrementLengthReductionFactor: Double` (get, set)
- `IncrementLengthReductionNumber: Int32` (get, set)
- `LineSearchMethodFactor: Double` (get, set)
- `LoadIncrementNumber: Int32` (get, set)
- `MatrixUpdateAfterEachIteration: Boolean` (get, set)
- `MatrixUpdateAfterEachSubdivision: Boolean` (get, set)
- `MaxDisplacement: Double` (get, set)
- `MaxLoadFactor: Double` (get, set)
- `MaximumIterationNumberForOneIncrement: Int32` (get, set)
- `MaximumNumberOfBFGSCorrections: Int32` (get, set)
- `MaximumNumberOfLineSearches: Int32` (get, set)
- `NodeNumber: Int32` (get, set)
- `PDelta: Boolean` (get, set)
- `ResidualForcesRelativeCodeTolerance: Double` (get, set)
- `ResultListEachIteration: Boolean` (get, set)
- `Stiff: Boolean` (get, set)
**Methods:**
- `GetSettingsFromPreferences() -> Void`
- `SaveSettingsInPreferences() -> Void`

### `IRobotNonlinearAnalysisAlgorithmType` (enum)
- `I_NAAT_INCREMENTAL_METHOD = 0`
- `I_NAAT_DIRECT_ITERATION_METHOD = 1`
- `I_NAAT_ARC_LENGTH_METHOD = 2`
- `I_NAAT_PREDICTOR_CORRECTOR_METHOD = 3`

### `IRobotBucklingAnalysisParams` (interface)
**Properties:**
- `Increment: Int32` (get, set)
- `IsNonlinear: Boolean` (get)
- `IterationsCount: Int32` (get, set)
- `Method: IRobotBucklingAnalysisMethod` (get, set)
- `ModesCount: Int32` (get, set)
- `NonlinearParams: RobotNonlinearAnalysisParams` (get)
- `Shift: Double` (get, set)
- `SturmVerification: Boolean` (get, set)
- `Tolerance: Double` (get, set)

### `IRobotBucklingAnalysisMethod` (enum)
- `I_BAM_SUBSPACE_ITERATION = 0`
- `I_BAM_BLOCK_SUBSPACE_ITERATION = 1`

### `IRobotSpectralAnalysisParams` (interface)
**Properties:**
- `Direction: RobotGeoPoint3D` (get, set)
- `ExcitationDir: RobotDynamicAnalysisExcitationDirection` (get)
- `Filter: RobotCaseAnalysisModesFilter` (get, set)
- `Spectrum: RobotSpectralAnalysisSpectrum` (get, set)

### `IRobotSeismicAnalysis_EC8_Params` (interface)
**Properties:**
- `Ag: Double` (get, set)
- `BehaviorFactor: Double` (get, set)
- `Direction: RobotGeoPoint3D` (get, set)
- `DirectionType: IRobotSeismicAnalysisDirectionType` (get, set)
- `ExcitationDir: RobotDynamicAnalysisExcitationDirection` (get)
- `Filter: RobotCaseAnalysisModesFilter` (get, set)
- `GroundType: IRobotSeismicAnalysis_EC8_GroundType` (get, set)
- `ResidualMode: RobotSeismicResidualMode` (get)
- `Spectrum: IRobotSeismicAnalysisSpectrumType` (get, set)
- `SpectrumType: IRobotSeismicAnalysis_EC8_SpectrumType` (get, set)

### `IRobotSeismicAnalysis_RPA_2003_Params` (interface)
**Properties:**
- `BehaviorFactor: Double` (get, set)
- `ExcitationDir: RobotDynamicAnalysisExcitationDirection` (get)
- `Filter: RobotCaseAnalysisModesFilter` (get, set)
- `QualityCoef: Double` (get, set)
- `ResidualMode: RobotSeismicResidualMode` (get)
- `Site: IRobotSeismicAnalysis_RPA_2003_SiteType` (get, set)
- `Usage: IRobotSeismicAnalysis_RPA_2003_UsageType` (get, set)
- `Zone: IRobotSeismicAnalysis_RPA_2003_ZoneType` (get, set)

### `IRobotSeismicAnalysis_PS_92_2008_Params` (interface)
**Properties:**
- `Ag: Double` (get, set)
- `BehaviorFactor: Double` (get, set)
- `Direction: RobotGeoPoint3D` (get, set)
- `DirectionType: IRobotSeismicAnalysisDirectionType` (get, set)
- `ExcitationDir: RobotDynamicAnalysisExcitationDirection` (get)
- `Filter: RobotCaseAnalysisModesFilter` (get, set)
- `ResidualMode: RobotSeismicResidualMode` (get)
- `Site: IRobotSeismicAnalysis_PS_92_2008_SiteType` (get, set)
- `SiteEnvelope: RobotSeismicAnalysis_PS_92_2008_SiteEnvelope` (get)
- `SpectrumType: IRobotSeismicAnalysisSpectrumType` (get, set)
- `StructureType: IRobotSeismicAnalysis_PS_92_2008_StructureType` (get, set)
- `Topography: Double` (get, set)
- `ZoneType: IRobotSeismicAnalysis_PS_92_2008_ZoneType` (get, set)

### `IRobotCodeCmbActionServer` (interface)
**Properties:**
- `Count: Int32` (get)
**Methods:**
- `GetCoeff(idx: Int32, coeff_type: IRobotCodeCmbActionCoeffType) -> Double`
- `GetName(idx: Int32) -> String`
- `GetNature(idx: Int32) -> IRobotCaseNature`
- `New(case_nature: IRobotCaseNature, _name: String) -> Int32`
- `Remove(idx: Int32) -> Void`
- `SetCoeff(idx: Int32, coeff_type: IRobotCodeCmbActionCoeffType, coeff_val: Double) -> Void`
- `SetName(idx: Int32, _name: String) -> Void`
- `SetNature(idx: Int32, case_nat: IRobotCaseNature) -> Void`

### `IRobotCodeCmbCombs` (interface)
**Properties:**
- `Count: Int32` (get)
**Methods:**
- `Get(idx: Int32, limit_state: IRobotLimitState&, cmb_type: IRobotCodeCmbCombType&, _name: String&, dead_coef: Int16&, live_coef: Int16&, acc_coef: Int16&, seis_coef: Int16&) -> Void`
- `New(lim_state: IRobotLimitState, cmb_type: IRobotCodeCmbCombType, _name: String, dead_coeff: Int16, live_coeff: Int16, acc_coeff: Int16, seis_coeff: Int16) -> Int32`
- `Remove(idx: Int32) -> Void`
- `Set(idx: Int32, limit_state: IRobotLimitState, cmb_type: IRobotCodeCmbCombType, _name: String, dead_coef: Int16, live_coef: Int16, acc_coef: Int16, seis_coef: Int16) -> Void`

### `IRobotCodeCmbGenerationParams` (interface)
**Properties:**
- `ActiveCases: IRobotCollection` (get)
- `AllBars: Boolean` (get, set)
- `AllNodes: Boolean` (get, set)
- `BarSel: String` (get, set)
- `ExtremalSnowFactor: Double` (get, set)
- `GenType: IRobotCodeCmbGenerationType` (get, set)
- `Groups: RobotCodeCmbGroupServer` (get)
- `NodeSel: String` (get, set)
- `PointsOnBar: Int16` (get, set)
- `Regulations: RobotCodeCmbRegulations` (get)
- `Relations: RobotCodeCmbGroupRelationServer` (get)
- `Simplified: Boolean` (get, set)
**Methods:**
- `IsCombinationSelected(cmd_idx: Int32) -> Boolean`
- `IsCombinationTypeSelected(_cmb_type: IRobotCombinationType) -> Boolean`
- `IsDecidingValueSelected(dvalue: IRobotCodeCmbDecidingValueType) -> Boolean`
- `SelectCombination(cmb_idx: Int32, _select: Boolean) -> Void`
- `SelectCombinationType(_cmb_type: IRobotCombinationType, _select: Boolean) -> Void`
- `SelectDecidingValue(dvalue: IRobotCodeCmbDecidingValueType, _select: Boolean) -> Void`

### `IRobotCodeCmbRegulations` (interface)
**Properties:**
- `Actions: RobotCodeCmbActionServer` (get)
- `CodeName: String` (get, set)
- `Combinations: RobotCodeCmbCombs` (get)
- `IsEuroCode: Boolean` (get, set)
- `MaterialType: IRobotMaterialType` (get, set)
- `Version: String` (get, set)

**Feasible via API: yes**

## 7. Results

`IRobotResultServer` (including `Query(params, results)`), `IRobotResultQueryParams`, `IRobotResultQueryReturnType`, bar stresses (`IRobotBarStressServer`, `IRobotBarStressData`), and finite element panel results (`IRobotFeResultServer`, `IRobotFeResultParams`, `IRobotFeResultDetailed`, `IRobotFeResultPrincipal`, `IRobotFeResultReduced`, `IRobotFeResultComplex`, `IRobotFeResultReinforcement`, `IRobotFeResultType`).

### `IRobotResultServer` (interface)
**Properties:**
- `Advanced: RobotAdvancedResultServer` (get)
- `Any: RobotUniversalResultAccess` (get)
- `Available: Int32` (get)
- `Bars: RobotBarResultServer` (get)
- `CalculationResume: RobotCalculationResume` (get)
- `Extremes: RobotExtremeResultServer` (get)
- `FiniteElems: RobotFeResultServer` (get)
- `Nodes: RobotNodeResultServer` (get)
- `Status: IRobotResultStatusType` (get)
- `Storeys: RobotStoreyResultServer` (get)
- `Total: RobotStructureValues` (get)
**Methods:**
- `Query(_params: RobotResultQueryParams, _ret_results: RobotResultRowSet) -> IRobotResultQueryReturnType`

### `IRobotResultQueryParams` (interface)
**Properties:**
- `ResultIds: IRobotNumbersArray` (get)
- `Selection: RobotMultiSelection` (get)
**Methods:**
- `GetParam(_param_id: IRobotResultParamType) -> Object`
- `IsParamSet(_param_id: IRobotResultParamType) -> Boolean`
- `Reset() -> Void`
- `SetParam(_param_id: IRobotResultParamType, _param_value: Object) -> Void`

### `IRobotResultQueryReturnType` (enum)
- `I_RQRT_DONE = 1`
- `I_RQRT_MORE_AVAILABLE = 2`

### `IRobotBarStressServer` (interface)
**Methods:**
- `DynCombValue(bar_num: Int32, case_num: Int32, mode_cmb: IRobotModeCombinationType, pos: Double) -> RobotBarStressData`
- `DynValue(bar_num: Int32, case_num: Int32, mode_num: Int32, pos: Double) -> RobotBarStressData`
- `Value(bar_num: Int32, case_num: Int32, pos: Double) -> RobotBarStressData`
- `ValueEx(bar_num: Int32, case_num: Int32, case_cmpnt: Int32, pos: Double) -> RobotBarStressData`

### `IRobotBarStressData` (interface)
**Properties:**
- `FXSX: Double` (get)
- `ShearY: Double` (get)
- `ShearZ: Double` (get)
- `Smax: Double` (get)
- `SmaxMY: Double` (get)
- `SmaxMZ: Double` (get)
- `Smin: Double` (get)
- `SminMY: Double` (get)
- `SminMZ: Double` (get)
- `Torsion: Double` (get)

### `IRobotFeResultServer` (interface)
**Properties:**
- `PanelCuts: RobotPanelCutMngr` (get)
**Methods:**
- `Complex(_param: RobotFeResultParams) -> RobotFeResultComplex`
- `Detailed(_param: RobotFeResultParams) -> RobotFeResultDetailed`
- `MaxValue(_params: RobotFeExtremeParams) -> RobotFeExtremeValue`
- `MinValue(_params: RobotFeExtremeParams) -> RobotFeExtremeValue`
- `MultiMaxValue(_params: RobotFeExtremeParams, _result_ids: RobotFeMultiResultType) -> RobotFeMultiExtremeValue`
- `MultiMinValue(_params: RobotFeExtremeParams, _result_ids: RobotFeMultiResultType) -> RobotFeMultiExtremeValue`
- `Principal(_param: RobotFeResultParams) -> RobotFeResultPrincipal`
- `Reduced(_panel: Int32, _cut: IRobotFeResultReducedCutPosition, _case: Int32) -> RobotFeResultReduced`
- `ReducedEx(_panel: Int32, _part_idx: Int32, _cut_pos: IRobotFeResultReducedCutPosition, _case: Int32, _case_cmpnt: Int32) -> RobotFeResultReduced`
- `Reinforcement(_elem_or_panel: Int32, _node: Int32) -> RobotFeResultReinforcement`

### `IRobotFeResultParams` (interface)
**Properties:**
- `CalcMethod: IRobotReinforceCalcMethods` (get, set)
- `Case: Int32` (get, set)
- `CaseCmpnt: Int32` (get, set)
- `Element: Int32` (get, set)
- `Layer: IRobotFeLayerType` (get, set)
- `LayerArbitraryValue: Double` (get, set)
- `ModeCmb: IRobotModeCombinationType` (get, set)
- `Node: Int32` (get, set)
- `Panel: Int32` (get, set)
**Methods:**
- `GetDirX(_x: Double&, _y: Double&, _z: Double&) -> IRobotObjLocalXDirDefinitionType`
- `SetDirX(_def_type: IRobotObjLocalXDirDefinitionType, _x: Double, _y: Double, _z: Double) -> Void`

### `IRobotFeResultDetailed` (interface)
**Properties:**
- `MXX: Double` (get)
- `MXY: Double` (get)
- `MYY: Double` (get)
- `NXX: Double` (get)
- `NXY: Double` (get)
- `NYY: Double` (get)
- `PNorm: Double` (get)
- `QXX: Double` (get)
- `QYY: Double` (get)
- `RNorm: Double` (get)
- `RXX: Double` (get)
- `RYY: Double` (get)
- `SXX: Double` (get)
- `SXY: Double` (get)
- `SYY: Double` (get)
- `TXX: Double` (get)
- `TYY: Double` (get)
- `UXX: Double` (get)
- `UYY: Double` (get)
- `WNorm: Double` (get)

### `IRobotFeResultPrincipal` (interface)
**Properties:**
- `M1: Double` (get)
- `M1_2: Double` (get)
- `M2: Double` (get)
- `MAL: Double` (get)
- `N1: Double` (get)
- `N1_2: Double` (get)
- `N2: Double` (get)
- `NAL: Double` (get)
- `Q1_2: Double` (get)
- `S1: Double` (get)
- `S1_2: Double` (get)
- `S2: Double` (get)
- `SAL: Double` (get)
- `T1_2: Double` (get)
- `U: Double` (get)
- `UGX: Double` (get)
- `UGY: Double` (get)
- `UGZ: Double` (get)

### `IRobotFeResultReduced` (interface)
**Properties:**
- `CutPos: IRobotFeResultReducedCutPosition` (get)
- `Height: Double` (get)
- `Length: Double` (get)
- `MY: Double` (get)
- `MZ: Double` (get)
- `NX: Double` (get)
- `NodeLeftBottom: Int32` (get)
- `NodeLeftTop: Int32` (get)
- `NodeRightBottom: Int32` (get)
- `NodeRightTop: Int32` (get)
- `SE: Double` (get)
- `SO: Double` (get)
- `T: Double` (get)
- `TY: Double` (get)
- `TZ: Double` (get)

### `IRobotFeResultComplex` (interface)
**Properties:**
- `MXX_BOTTOM: Double` (get)
- `MXX_TOP: Double` (get)
- `MYY_BOTTOM: Double` (get)
- `MYY_TOP: Double` (get)
- `M_MISES: Double` (get)
- `N_MISES: Double` (get)
- `S_MISES: Double` (get)

### `IRobotFeResultReinforcement` (interface)
**Properties:**
- `AX: Double` (get)
- `AX_BOTTOM: Double` (get)
- `AX_TOP: Double` (get)
- `AY: Double` (get)
- `AY_BOTTOM: Double` (get)
- `AY_TOP: Double` (get)
- `A_MIN: Double` (get)
- `CalcError: Boolean` (get)
- `E_AX_BOTTOM: Double` (get)
- `E_AX_TOP: Double` (get)
- `E_AY_BOTTOM: Double` (get)
- `E_AY_TOP: Double` (get)
- `F: Double` (get)

### `IRobotFeResultType` (enum)
- `I_FRT_REINF_AX_TOP = 0`
- `I_FRT_REINF_AX_BOTTOM = 1`
- `I_FRT_REINF_AY_TOP = 2`
- `I_FRT_REINF_AY_BOTTOM = 3`
- `I_FRT_REINF_E_AX_TOP = 4`
- `I_FRT_REINF_E_AX_BOTTOM = 5`
- `I_FRT_REINF_E_AY_TOP = 6`
- `I_FRT_REINF_E_AY_BOTTOM = 7`
- `I_FRT_REINF_A_MIN = 8`
- `I_FRT_REINF_AX = 9`
- `I_FRT_REINF_AY = 10`
- `I_FRT_REINF_F = 11`
- `I_FRT_DETAILED_SXX = 483`
- `I_FRT_DETAILED_SYY = 484`
- `I_FRT_DETAILED_SXY = 485`
- `I_FRT_PRINCIPAL_S1 = 487`
- `I_FRT_PRINCIPAL_S2 = 488`
- `I_FRT_PRINCIPAL_SAL = 489`
- `I_FRT_PRINCIPAL_S1_2 = 490`
- `I_FRT_COMPLEX_S_MISES = 491`
- `I_FRT_DETAILED_NXX = 492`
- `I_FRT_DETAILED_NYY = 493`
- `I_FRT_DETAILED_NXY = 494`
- `I_FRT_PRINCIPAL_N1 = 496`
- `I_FRT_PRINCIPAL_N2 = 497`
- `I_FRT_PRINCIPAL_NAL = 498`
- `I_FRT_PRINCIPAL_N1_2 = 499`
- `I_FRT_COMPLEX_N_MISES = 500`
- `I_FRT_DETAILED_MXX = 501`
- `I_FRT_DETAILED_MYY = 502`
- `I_FRT_DETAILED_MXY = 503`
- `I_FRT_PRINCIPAL_M1 = 505`
- `I_FRT_PRINCIPAL_M2 = 506`
- `I_FRT_PRINCIPAL_MAL = 507`
- `I_FRT_PRINCIPAL_M1_2 = 508`
- `I_FRT_COMPLEX_M_MISES = 509`
- `I_FRT_DETAILED_TXX = 510`
- `I_FRT_DETAILED_TYY = 511`
- `I_FRT_PRINCIPAL_T1_2 = 517`
- `I_FRT_DETAILED_QXX = 519`
- `I_FRT_DETAILED_QYY = 520`
- `I_FRT_PRINCIPAL_Q1_2 = 526`
- `I_FRT_DETAILED_WNORM = 531`
- `I_FRT_DETAILED_UXX = 537`
- `I_FRT_DETAILED_UYY = 538`
- `I_FRT_DETAILED_RXX = 546`
- `I_FRT_DETAILED_RYY = 547`
- `I_FRT_DETAILED_RNORM = 549`
- `I_FRT_DETAILED_PNORM = 558`
- `I_FRT_COMPLEX_MXX_TOP_WA = 889`
- `I_FRT_COMPLEX_MXX_BOTTOM_WA = 890`
- `I_FRT_COMPLEX_MYY_TOP_WA = 891`
- `I_FRT_COMPLEX_MYY_BOTTOM_WA = 892`
- `I_FRT_COMPLEX_MXX_TOP_NEN = 893`
- `I_FRT_COMPLEX_MXX_BOTTOM_NEN = 894`
- `I_FRT_COMPLEX_MYY_TOP_NEN = 895`
- `I_FRT_COMPLEX_MYY_BOTTOM_NEN = 896`
- `I_FRT_REDUCED_NX = 1217`
- `I_FRT_REDUCED_MZ = 1218`
- `I_FRT_REDUCED_TY = 1219`
- `I_FRT_REDUCED_SO = 1220`
- `I_FRT_REDUCED_SE = 1221`
- `I_FRT_REDUCED_T = 1222`
- `I_FRT_REDUCED_TZ = 1223`
- `I_FRT_REDUCED_MY = 1224`
- `I_FRT_REDUCED_LENGTH = 1225`
- `I_FRT_REDUCED_HEIGHT = 1226`
- `I_FRT_PRINCIPAL_UGX = 1302`
- `I_FRT_PRINCIPAL_UGY = 1303`
- `I_FRT_PRINCIPAL_UGZ = 1304`
- `I_FRT_PRINCIPAL_U = 1305`

### `IRobotFeResultSmoothing` (enum)
- `I_FRS_NO_SMOOTHING = 0`
- `I_FRS_GLOBAL_SMOOTHING = 1`
- `I_FRS_SMOOTHING_WITHIN_A_PANEL = 2`
- `I_FRS_SMOOTHING_ACCORDING_TO_SELECTION = 3`
- `I_FRS_IN_ELEMENT_CENTER = 4`

**Feasible via API: yes**

## 8. Design

Steel design (`RDimServer`, `IRDimServer`, `IRDimCalcEngine`, `IRDimMembCalc`, `IRDimCalcParam`, `IRDimCalcConf`, `IRDimGroups`, `IRDimMembers`) and RC design (`IRConcrCalcEngine`, `IRConcrMemberRequiredReinfEngine`, `IRConcrMemberRequiredReinfCalcParams`, `IRConcrSlabRequiredReinfEngine`, `IRConcrSlabRequiredReinfCalcParams`).

### `RDimServer` (interface)

### `IRDimServer` (interface)
**Properties:**
- `CalculEngine: IRDimCalcEngine` (get)
- `Connection: RDimConnection` (get)
- `GroupsService: RDimGroups` (get)
- `MembersService: RDimMembers` (get)
- `Mode: IRDimServerMode` (set)

### `IRDimServerMode` (enum)
- `I_DSM_STEEL = 1`
- `I_DSM_TIMBER = 2`

### `IRDimCalcEngine` (interface)
**Methods:**
- `GetCalcConf() -> IRDimCalcConf`
- `GetCalcParam() -> IRDimCalcParam`
- `Results() -> IRDimAllRes`
- `SetCalcConf(val: IRDimCalcConf) -> Void`
- `SetCalcParam(val: IRDimCalcParam) -> Void`
- `Solve(observer: Object) -> Void`
- `Terminate() -> Void`

### `IRDimMembCalc` (interface)
**Properties:**
- `IsClientLimitStateService: Int32` (get)
- `IsExtraMomentsSet1: Int32` (get)
- `IsExtraMomentsSet2: Int32` (get)
- `IsIntPointsMomentsSet1: Int32` (get)
- `IsIntPointsMomentsSet2: Int32` (get)
- `MatStrengthCode: IRDimMembCalcMatStrengthCode` (get)
- `MessagesNum: Int32` (get)
**Methods:**
- `CalculBuckling() -> Void`
- `CalculDeflDisp(dd: RDimDeflDisp) -> Int32`
- `CalculMember() -> IRDimMembCalcRetValue`
- `Finish(fin: IRDimMembCalcFinishType) -> Void`
- `GetDeflDispMaxRatio() -> Double`
- `GetMessage(message_no: Int32, Language: Int32) -> String`
- `GetMessageType(message_no: Int32) -> IRDimMembCalcMessageType`
- `GetRatio() -> Double`
- `GetResultsInterface() -> IRDimMembRes`
- `ReCalculDeflForProf(CoefY: Double, CoefZ: Double) -> Int32`
- `SetAutoInitDeflections(defl_y: Double, defl_z: Double) -> Void`
- `SetCalcState(st: RDimCalcState) -> Void`
- `SetEffDef(eff_data: RDimEffDef) -> Void`
- `SetMatDef(mat_def: RDimMatDef) -> Void`
- `SetMembDef(memb_def: RDimMembDef) -> Void`
- `SetProfDef(prof_def: RDimProfDef) -> Void`

### `IRDimCalcParam` (interface)
**Properties:**
- `VerifType: IRDimCalcParamVerifType` (get)
**Methods:**
- `GetLimitState(Type: IRDimCalcParamLimitStateType) -> Int32`
- `GetLoadsList(in: RDimStream) -> Void`
- `GetObjsList(in: RDimStream) -> Void`
- `GetOptimParam() -> IRDimOptimParam`
- `GetSlsLoadsList(in: RDimStream) -> Void`
- `GetUlsLoadsList(in: RDimStream) -> Void`
- `SetLimitState(Type: IRDimCalcParamLimitStateType, val: Int32) -> Void`
- `SetLoadsList(in: RDimStream) -> Void`
- `SetObjsList(Type: IRDimCalcParamVerifType, in: RDimStream) -> Void`
- `SetOptimParam(val: IRDimOptimParam) -> Void`
- `SetSlsLoadsList(in: RDimStream) -> Void`
- `SetUlsLoadsList(in: RDimStream) -> Void`

### `IRDimCalcConf` (interface)
**Properties:**
- `CasesNum: Int32` (get)
- `NPointsNum: Int32` (get, set)
**Methods:**
- `ClearUserCharPoints() -> Void`
- `GetAutoDeflectionsLoadCase(case_no: Int32&, comp_index: Int32&) -> Void`
- `GetCaseCompNum(case_no: Int32) -> Int32`
- `GetCaseName(case_no: Int32, comp_index: Int32) -> String`
- `GetCaseNo(index: Int32) -> Int32`
- `GetParamValue(_type: IRDimCalcConfValueType) -> Double`
- `GetUserCharPointsNum() -> Int32`
- `IsFlagSet(_type: IRDimCalcConfFlagType) -> Int32`
- `ModalEditBasicParams() -> Void`
- `ReadClientData(ret: RDimStream) -> Void`
- `ReadUserCharPoint(no: Int32) -> Double`
- `SetAutoDeflectionsLoadCase(case_no: Int32, comp_index: Int32) -> Void`
- `SetFlag(_type: IRDimCalcConfFlagType, val: Int32) -> Void`
- `SetParamValue(_type: IRDimCalcConfValueType, val: Double) -> Void`
- `WriteClientData(val: RDimStream) -> Void`
- `WriteUserCharPoint(val: Double) -> Void`

### `IRDimGroups` (interface)
**Properties:**
- `Count: Int32` (get)
**Methods:**
- `Delete(no: Int32) -> Void`
- `Generate(in: Object) -> Void`
- `Get(no: Int32) -> RDimGroup`
- `GetParamProfsPattern(in: Object) -> Void`
- `GetUserNo(index: Int32) -> Int32`
- `New(like_no: Int32, new_no: Int32) -> RDimGroup`
- `Save(val: RDimGroup) -> Void`
- `SetParamProfsPattern(in: Object) -> Void`

### `IRDimMembers` (interface)
**Properties:**
- `Count: Int32` (get)
- `DefDataService: RDimMembDefDataSrv` (get)
**Methods:**
- `Delete(no: Int32) -> Int32`
- `Generate(in: Object) -> Void`
- `Get(no: Int32) -> RDimMember`
- `GetUserNo(index: Int32) -> Int32`
- `New(like_no: Int32, new_no: Int32) -> RDimMember`
- `Save(val: RDimMember) -> Void`

### `IRConcrCalcEngine` (interface)
**Properties:**
- `MemberRequiredReinf: RConcrMemberRequiredReinfEngine` (get)
- `SlabRequiredReinf: RConcrSlabRequiredReinfEngine` (get)

### `IRConcrMemberRequiredReinfEngine` (interface)
**Properties:**
- `Params: RConcrMemberRequiredReinfCalcParams` (get)
**Methods:**
- `Calculate() -> Boolean`
- `GetCalculatedMembers() -> RobotSelection`

### `IRConcrMemberRequiredReinfCalcParams` (interface)
**Properties:**
- `BeamPointsType: IRConcrBeamCalcPointDefinitionType` (get, set)
- `BeamPointsValue: Double` (get, set)
- `CasesALS: RobotSelection` (get)
- `CasesSLS: RobotSelection` (get)
- `CasesULS: RobotSelection` (get)
- `CombALS: Boolean` (get, set)
- `CombSLS: Boolean` (get, set)
- `CombULS: Boolean` (get, set)
- `Members: RobotSelection` (get)

### `IRConcrSlabRequiredReinfEngine` (interface)
**Properties:**
- `Params: RConcrSlabRequiredReinfCalcParams` (get)
**Methods:**
- `Calculate() -> Boolean`
- `GetCalculatedPanels() -> RobotSelection`

### `IRConcrSlabRequiredReinfCalcParams` (interface)
**Properties:**
- `CasesACC: RobotSelection` (get)
- `CasesSLS: RobotSelection` (get)
- `CasesULS: RobotSelection` (get)
- `DisplayErrors: Boolean` (get, set)
- `ForcesReduction: Boolean` (get, set)
- `GloballyAvgDesginForces: Boolean` (get, set)
- `Method: IRobotReinforceCalcMethods` (get, set)
- `Panels: RobotSelection` (get)

**Feasible via API: yes**

## 9. Views and reports

Views (`IRobotViewMngr`, `IRobotView`, `IRobotView2`, `IRobotView3`), window (`IRobotWindow`, `IRobotWindowState`), screen capture (`IRobotScreenCaptureMngr`, `IRobotViewScreenCaptureParams`, `IRobotTableScreenCaptureParams`), and printouts / calculation notes (`IRobotPrintEngine`, `IRobotPrintable`).

### `IRobotViewMngr` (interface)
**Properties:**
- `CurrentLayout: IRobotLayoutId` (get, set)
- `NewViewAsTab: Boolean` (get, set)
- `RecycleViews: Boolean` (get, set)
- `TableCount: Int32` (get)
- `ViewCount: Int32` (get)
**Methods:**
- `CreateFromSc(sc_name: String) -> Object`
- `CreateRtfView() -> RobotRtfView`
- `CreateTable(tt: IRobotTableType, tdt: IRobotTableDataType) -> RobotTable`
- `CreateView(vt: IRobotViewType) -> IRobotView`
- `GetTable(_table_idx: Int32) -> RobotTableFrame`
- `GetView(_view_idx: Int32) -> RobotView`
- `Refresh() -> Void`
- `ShowDialog(_dlg_id: IRobotDialogId, _parent_wnd: Int32, _modal: Boolean) -> Object`

### `IRobotView` (interface)
**Properties:**
- `DiagramMagnification: Int32` (get, set)
- `GridVisible: Int32` (get, set)
- `ParamsBarMap: RobotViewBarMapParams` (get)
- `ParamsDiagram: RobotViewDiagramParams` (get)
- `ParamsDisplay: RobotViewDisplayParams` (get)
- `ParamsFeMap: RobotViewFeMapParams` (get)
- `Printable: RobotPrintable` (get)
- `Projection: IRobotViewProjection` (get, set)
- `RulerVisible: Int32` (get, set)
- `Selection: RobotMultiSelection` (get)
- `StructAxisVisible: Int32` (get, set)
- `SymbolMagnification: Int32` (get, set)
- `Title: String` (get, set)
- `Type: IRobotViewType` (get)
- `Visible: Int32` (get, set)
**Methods:**
- `CopyToClipboard() -> Void`
- `GetRotationPoint() -> RobotGeoPoint3D`
- `GetScale(scale_id: Int32) -> Double`
- `GetSize(width_in_mm: Double&, height_in_mm: Double&) -> Void`
- `GetVisibilityStatus(status_id: IRobotViewVisibilityStatusType) -> IRobotViewVisibilityStatusValue`
- `GetWorkPoint() -> RobotGeoPoint3D`
- `GetZoom(left: Double&, top: Double&, right: Double&, bottom: Double&) -> Void`
- `IsLocal() -> Int32`
- `Redraw(force_init_zoom: Int32) -> Void`
- `Rotate(axis: IRobotGeoCoordinateAxis, _angle: Double) -> Void`
- `SetGlobal() -> Void`
- `SetLocal(_p1: RobotGeoPoint3D, _p2: RobotGeoPoint3D, _p3: RobotGeoPoint3D) -> Int32`
- `SetRotationPoint(rot_point: RobotGeoPoint3D) -> Void`
- `SetScale(scale_id: Int32, val: Double) -> Void`
- `SetSize(width_in_mm: Double, height_in_mm: Double) -> Void`
- `SetVisibilityStatus(status_id: IRobotViewVisibilityStatusType, status_value: IRobotViewVisibilityStatusValue) -> Void`
- `SetWorkPoint(Point: RobotGeoPoint3D) -> Void`
- `SetZoom(left: Double, top: Double, right: Double, bottom: Double) -> Void`

### `IRobotView2` (interface)
**Properties:**
- `DiagramMagnification: Int32` (get, set)
- `GridVisible: Int32` (get, set)
- `ParamsBarMap: RobotViewBarMapParams` (get)
- `ParamsDiagram: RobotViewDiagramParams` (get)
- `ParamsDisplay: RobotViewDisplayParams` (get)
- `ParamsFeMap: RobotViewFeMapParams` (get)
- `ParamsPanelCut: RobotViewPanelCutParams` (get)
- `Printable: RobotPrintable` (get)
- `Projection: IRobotViewProjection` (get, set)
- `RulerVisible: Int32` (get, set)
- `Selection: RobotMultiSelection` (get)
- `StructAxisVisible: Int32` (get, set)
- `SymbolMagnification: Int32` (get, set)
- `Title: String` (get, set)
- `Type: IRobotViewType` (get)
- `UserControl: Boolean` (get, set)
- `Visible: Int32` (get, set)
- `Window: RobotWindow` (get)
**Methods:**
- `CopyToClipboard() -> Void`
- `GetRotationPoint() -> RobotGeoPoint3D`
- `GetScale(scale_id: Int32) -> Double`
- `GetSize(width_in_mm: Double&, height_in_mm: Double&) -> Void`
- `GetVisibilityStatus(status_id: IRobotViewVisibilityStatusType) -> IRobotViewVisibilityStatusValue`
- `GetWorkPoint() -> RobotGeoPoint3D`
- `GetZoom(left: Double&, top: Double&, right: Double&, bottom: Double&) -> Void`
- `IsLocal() -> Int32`
- `Redraw(force_init_zoom: Int32) -> Void`
- `Rotate(axis: IRobotGeoCoordinateAxis, _angle: Double) -> Void`
- `SetGlobal() -> Void`
- `SetLocal(_p1: RobotGeoPoint3D, _p2: RobotGeoPoint3D, _p3: RobotGeoPoint3D) -> Int32`
- `SetRotationPoint(rot_point: RobotGeoPoint3D) -> Void`
- `SetScale(scale_id: Int32, val: Double) -> Void`
- `SetSize(width_in_mm: Double, height_in_mm: Double) -> Void`
- `SetVisibilityStatus(status_id: IRobotViewVisibilityStatusType, status_value: IRobotViewVisibilityStatusValue) -> Void`
- `SetWorkPoint(Point: RobotGeoPoint3D) -> Void`
- `SetZoom(left: Double, top: Double, right: Double, bottom: Double) -> Void`

### `IRobotView3` (interface)
**Properties:**
- `DiagramMagnification: Int32` (get, set)
- `GridVisible: Int32` (get, set)
- `ParamsBarMap: RobotViewBarMapParams` (get)
- `ParamsDiagram: RobotViewDiagramParams` (get)
- `ParamsDisplay: RobotViewDisplayParams` (get)
- `ParamsFeMap: RobotViewFeMapParams` (get)
- `ParamsPanelCut: RobotViewPanelCutParams` (get)
- `Printable: RobotPrintable` (get)
- `Projection: IRobotViewProjection` (get, set)
- `RulerVisible: Int32` (get, set)
- `Selection: RobotMultiSelection` (get)
- `StructAxisVisible: Int32` (get, set)
- `SymbolMagnification: Int32` (get, set)
- `Title: String` (get, set)
- `Type: IRobotViewType` (get)
- `UserControl: Boolean` (get, set)
- `Visible: Int32` (get, set)
- `Window: RobotWindow` (get)
**Methods:**
- `CopyToClipboard() -> Void`
- `GetRotationPoint() -> RobotGeoPoint3D`
- `GetScale(scale_id: Int32) -> Double`
- `GetSize(width_in_mm: Double&, height_in_mm: Double&) -> Void`
- `GetVisibilityStatus(status_id: IRobotViewVisibilityStatusType) -> IRobotViewVisibilityStatusValue`
- `GetWorkPoint() -> RobotGeoPoint3D`
- `GetZoom(left: Double&, top: Double&, right: Double&, bottom: Double&) -> Void`
- `IsLocal() -> Int32`
- `MakeScreenCapture(_sc_params: RobotViewScreenCaptureParams) -> Void`
- `Redraw(force_init_zoom: Int32) -> Void`
- `Rotate(axis: IRobotGeoCoordinateAxis, _angle: Double) -> Void`
- `SetGlobal() -> Void`
- `SetLocal(_p1: RobotGeoPoint3D, _p2: RobotGeoPoint3D, _p3: RobotGeoPoint3D) -> Int32`
- `SetRotationPoint(rot_point: RobotGeoPoint3D) -> Void`
- `SetScale(scale_id: Int32, val: Double) -> Void`
- `SetSize(width_in_mm: Double, height_in_mm: Double) -> Void`
- `SetVisibilityStatus(status_id: IRobotViewVisibilityStatusType, status_value: IRobotViewVisibilityStatusValue) -> Void`
- `SetWorkPoint(Point: RobotGeoPoint3D) -> Void`
- `SetZoom(left: Double, top: Double, right: Double, bottom: Double) -> Void`

### `IRobotWindow` (interface)
**Properties:**
- `Caption: String` (get, set)
- `Handle: Int32` (get)
- `IsActive: Int32` (get)
- `State: IRobotWindowState` (get, set)
**Methods:**
- `Activate() -> Void`
- `SendMessage(_msg_id: Int32, _w_param: Int32, _l_param: Int32) -> Void`

### `IRobotWindowState` (enum)
- `I_WS_NORMAL = 0`
- `I_WS_MAXIMIZE = 1`
- `I_WS_MINIMIZE = 2`

### `IRobotScreenCaptureMngr` (interface)
**Properties:**
- `Count: Int32` (get)
**Methods:**
- `Find(sc_name: String) -> Int32`
- `Get(idx: Int32) -> String`
- `Remove(sc_name: String) -> Void`

### `IRobotViewScreenCaptureParams` (interface)
**Properties:**
- `Comment: String` (get, set)
- `IncludeDateAndTime: Boolean` (get, set)
- `Name: String` (get, set)
- `Orientation: IRobotPageSetupOrientation` (get, set)
- `Resolution: IRobotViewScreenCaptureResolution` (get, set)
- `ScaleAutomatic: Boolean` (get, set)
- `ScaleValue: Double` (get, set)
- `UpdateType: IRobotViewScreenCaptureUpdateType` (get, set)

### `IRobotTableScreenCaptureParams` (interface)
**Properties:**
- `AddInfoTab: Boolean` (get, set)
- `AdjustColumnWidth: Boolean` (get, set)
- `Comment: String` (get, set)
- `IncludeDateAndTime: Boolean` (get, set)
- `Name: String` (get, set)
- `UpdateType: IRobotTableScreenCaptureUpdateType` (get, set)

### `IRobotPrintEngine` (interface)
**Properties:**
- `IsWhilePreview: Boolean` (get)
- `OrganizerItems: RobotReportItemList` (get)
- `PageSetup: RobotPageSetup` (get)
- `ReportTemplates: RobotReportTemplateMngr` (get)
- `ScreenCaptures: RobotScreenCaptureMngr` (get)
**Methods:**
- `AddScToReport(sc_name: String) -> Boolean`
- `AddTemplateToReport(tmpl_name: String) -> Boolean`
- `AddToReport(Printable: RobotPrintable) -> Void`
- `ClosePreview() -> Void`
- `CreateReportFromOrganizer() -> Void`
- `ExternalPreviewReport(_format: IRobotExternalPreviewFormat) -> Void`
- `PreviewReport() -> Void`
- `PrintReport() -> Void`
- `RemoveFromReport(Printable: RobotPrintable) -> Void`
- `RemoveScFromReport(sc_name: String) -> Void`
- `ResetReport() -> Void`
- `SaveReportToFile(file_path: String, file_format: IRobotOutputFileFormat) -> Boolean`
- `SaveReportToOrganizer() -> Void`
- `SaveReportToTemplate(tmpl_name: String) -> Void`

### `IRobotPrintable` (interface)
**Properties:**
- `Comment: String` (get, set)
- `IncludeDateTime: Boolean` (get, set)
- `StartFromNewPage: Int32` (get, set)
- `Title: String` (get, set)
**Methods:**
- `SaveToFile(file_path: String, file_format: IRobotOutputFileFormat) -> Boolean`

**Feasible via API: yes**
