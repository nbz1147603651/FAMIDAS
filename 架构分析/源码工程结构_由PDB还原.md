# 由 PDB 路径还原的源码工程结构

- 来源：各 PE 模块调试目录中的 CodeView(RSDS) 记录
- PDB 条目：355；不同目录：38

## 目录（按出现模块数降序）

| 源码目录 | 模块数 |
|---|---|
| `D:\Work\Tonghao\BridgeDesigner\V2026\x64\Release\bin` | 201 |
| `H:\osg\bulid\bin\osgPlugins-3.6.5` | 181 |
| `H:\osg\bulid\bin` | 18 |
| `e:\work\Tonghao_3.1.20.69\Web1800\Release_Baseline\RTSSet\pdbs` | 5 |
| `G:\BridgeDesigner\BridgeDesigner\Main\x64\Release\bin` | 2 |
| `I:\thbim\commonModules\main\x64\Release\bin` | 2 |
| `C:\Users\qt\work\qt\qtbase\lib` | 2 |
| `e:\work\Tonghao_3.1.20.69\Web1800\Release_Baseline\RTSSet` | 2 |
| `H:\Release_Baseline\RTSSet\ch` | 2 |
| `` | 2 |
| `D:\MyWork\AccountController\Main\x64\Release\bin` | 1 |
| `D:\Work\Tonghao\BridgeDesigner\V2026\src\ReportToOffice\ClassOfficeLibrary\obj\Release` | 1 |
| `D:\ThirdParty\OpenInventor\OpenInventor\Coin3D\inventor\build\msvc141\Release` | 1 |
| `D:\ThirdParty\log4cplus\log4cplus-1.2.1\msvc2017\x64\bin.Release` | 1 |
| `D:\ThirdParty\lua\lua53\x64\Release\bin` | 1 |
| `D:\Builds\Slave\build\NoesisSDK\Bin\windows_x86_64` | 1 |
| `H:\dev\NoesisGUI-NativeSDK-2.1.0f1\Bin\windows_x86_64` | 1 |
| `f:\OpenSource\NPOI\npoi-2013\npoi-master\main\obj\Release` | 1 |
| `f:\OpenSource\NPOI\npoi-2013\npoi-master\ooxml\obj\Release` | 1 |
| `f:\OpenSource\NPOI\npoi-2013\npoi-master\ooxml\openxml4Net\obj\Release` | 1 |
| `f:\OpenSource\NPOI\npoi-2013\npoi-master\ooxml\OpenXmlFormats\obj\Release` | 1 |
| `D:\epplus\epplus\EPPlus\obj\Release` | 1 |
| `D:\OpenSceneGraph\OpenSceneGraph\Build\bin` | 1 |
| `D:\Work\Tonghao\BridgeDesigner\Main\x64\Release\bin` | 1 |
| `D:\Work\Tonghao\CommonModules\Main\x64\Release\bin` | 1 |
| `D:\ThirdParty\OpenInventor\OpenInventor\Coin3D\SoWin-1.3.0\build\msvc141\Release` | 1 |
| `D:\Work\Tonghao\BridgeDesigner\V2026\Release\bin` | 1 |
| `D:\Codejock Software\MFC\Xtreme ToolkitPro v18.4.0\bin\vc150x64` | 1 |
| `E:\BUILD\CM_XPM_WK\CM_RELEASE_6_50\wibu\dev\lib\Release\winX64V12U` | 1 |
| `e:\work\project\CAD2ACADLL\Release16` | 1 |
| `e:\work\project\CAD2ACADLL\Release17` | 1 |
| `d:\User\Cnc\SourceRTS\ChatLib\ChatLib\Release` | 1 |
| `e:\Work\Web1800\SourceRTS\DrawDemo\Release` | 1 |
| `D:\work\Trunk\Development\Web1800\UltraVNC1.1.0\winvnc\Release` | 1 |
| `D:\work\Trunk\Development\Web1800\UltraVNC1.1.0\vncviewer\Release` | 1 |
| `e:\Work.hw\Web1800\Release_Baseline\RTSSet` | 1 |
| `e:\work\64\Web1800\Release_Baseline\RTSSet\ch` | 1 |
| `E:\dev\OpenSceneGraph-3.6.5\build\bin\osgPlugins-3.6.5` | 1 |

## 按工程（PDB 所在目录名）归组

- **bin**（229 个模块）：`ACADAdaptor.pdb`、`ACADLL.pdb`、`AWData.pdb`、`AWInterface.pdb`、`AWP0.pdb`、`AWP1P.pdb`、`AWP2.pdb`、`AccountController.pdb`、`BIMRoadGraphData.pdb`、`BMEXT.pdb`、`BMObj.pdb`、`BMObjAssist.pdb`、`BW4GWMatSum.pdb`、`BWAlign.pdb` 等
- **osgPlugins-3.6.5**（91 个模块）：`osgdb_3dc.pdb`、`osgdb_3ds.pdb`、`osgdb_ac.pdb`、`osgdb_bmp.pdb`、`osgdb_bsp.pdb`、`osgdb_bvh.pdb`、`osgdb_cfg.pdb`、`osgdb_curl.pdb`、`osgdb_dae.pdb`、`osgdb_dds.pdb`、`osgdb_deprecated_osg.pdb`、`osgdb_deprecated_osganimation.pdb`、`osgdb_deprecated_osgfx.pdb`、`osgdb_deprecated_osgparticle.pdb` 等
- **Release**（12 个模块）：`ChatLib.pdb`、`ClassOfficeLibrary.pdb`、`DrawDemo.pdb`、`NPOI.OOXML.pdb`、`NPOI.OpenXml4Net.pdb`、`NPOI.OpenXmlFormats.pdb`、`NPOI.pdb`、`OfficeOpenXml.pdb`、`coin2.pdb`、`sowin1.pdb`、`vnchooks.pdb`、`vncviewer.pdb`
- **pdbs**（5 个模块）：`FileTransferLib.pdb`、`PopupLib.pdb`、`Update.pdb`、`Web1800Client.pdb`、`Web1800ClientLite.pdb`
- **RTSSet**（3 个模块）：`RSSClientSvrIns.pdb`、`Web1800ClientLiteService.pdb`、`Web1800Tunnel.pdb`
- **ch**（3 个模块）：`RTSClientTransaction.pdb`、`WebI800.pdb`、`zRTSHks.pdb`
- **windows_x86_64**（2 个模块）：`Noesis.pdb`、`NoesisApp.pdb`
- **lib**（2 个模块）：`Qt5Core.pdb`、`Qt5Gui.pdb`
- **bin.Release**（1 个模块）：`log4cplus.pdb`
- **vc150x64**（1 个模块）：`ToolkitPro1840vc150x64.pdb`
- **winX64V12U**（1 个模块）：`wupiengine.pdb`
- **Release16**（1 个模块）：`CAD2ACADLL16.pdb`
- **Release17**（1 个模块）：`CAD2ACADLL17.pdb`
