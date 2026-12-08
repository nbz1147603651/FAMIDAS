"""Adapter for edition-specific combination schedules supplied by the project."""
from math import isfinite


def use_project_package(project, output):
    code = output["standard"]
    try:
        packages = project.get("code_packages") or {}
        package = packages.get(code)
        if not isinstance(package, dict):
            raise ValueError(f"{code} 需要项目提供规范版次、来源和组合表")
        for key in ("edition", "reference"):
            if not isinstance(package.get(key), str) or not package[key].strip():
                raise ValueError(f"{code} 规则表缺少 {key}")
        output["profile"] = {key: package[key] for key in ("edition", "reference")}
        cases = {}
        for case in output["load_cases"]:
            name = case.get("name")
            if not isinstance(name, str) or not name.strip() or name.casefold() in cases:
                raise ValueError("输入工况名称重复或缺失")
            analysis = str(case.get("analysis", "ST")).upper()
            if analysis not in ("ST", "MV"):
                raise ValueError(f"工况 {name} 的 MIDAS 分析类型未支持")
            cases[name.casefold()] = (name, analysis)
        specs = package.get("combinations")
        if not isinstance(specs, list) or not 0 < len(specs) <= 4096:
            raise ValueError("需要 1 至 4096 条项目组合")
        names, accepted = set(cases), []
        for spec in specs:
            name = spec.get("name")
            if not isinstance(name, str) or not name.strip() or name != name.strip() or name.casefold() in names:
                raise ValueError("项目组合名称缺失、重复或与工况重名")
            names.add(name.casefold())
            family = spec.get("family")
            if not isinstance(family, str) or not family.strip():
                raise ValueError(f"{name} 缺少组合类别 family")
            if not isinstance(spec.get("terms"), list) or not spec["terms"]:
                raise ValueError(f"{name} 缺少工况与系数")
            terms, included = [], set()
            for term in spec["terms"]:
                key = term["case"].casefold()
                if key not in cases or key in included:
                    raise ValueError(f"{name} 引用未定义或重复的工况 {key}")
                factor = term["factor"]
                if isinstance(factor, bool) or not isinstance(factor, (int, float)) or not isfinite(factor):
                    raise ValueError(f"{name} 工况系数必须为有限数值")
                included.add(key)
                if factor:
                    case, analysis = cases[key]
                    terms.append({"case": case, "analysis": analysis, "factor": factor})
            if not terms:
                raise ValueError(f"{name} 的工况系数均为零")
            accepted.append({"name": name, "family": family, "terms": terms,
                             "equation": spec.get("label", "项目组合表"), "leading": None})
        output["combinations"] = accepted
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        output["errors"].append(str(exc))
    output["coverage"] = [
        {"item": "项目荷载组合表", "status": "已生成" if output["combinations"] else "待补资料",
         "detail": "按用户提交的版次和系数建立 MIDAS 组合，作用定义与条文符合性需复核。"},
        {"item": f"{code} 构件验算", "status": "待实现", "detail": "当前规则包未实现该规范的自动承载力及正常使用验算。"},
    ]
    output["warnings"].append(f"{code} 组合采用工程提交的系数表。构件验算须按所选规范另行完成。")
    return output
