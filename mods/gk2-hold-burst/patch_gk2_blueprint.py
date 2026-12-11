"""Request stock bursts on the equipped GK2 without consulting user settings."""
import copy
import json
import sys
from pathlib import Path


def vm_size(e):
    tag=e["$type"].split(".")[-1].split(",")[0][3:]
    if tag in ("Return","LetBool","JumpIfNot","Let","Context"):
        prefix={"Return":1,"LetBool":1,"JumpIfNot":5,"Let":9,"Context":13}[tag]
        return prefix+sum(vm_size(v) for v in e.values() if isinstance(v,dict)
                          and ".Expressions.EX_" in v.get("$type",""))
    if tag in ("FinalFunction","CallMath","LocalFinalFunction"):
        return 10+sum(map(vm_size,e["Parameters"]))
    if tag in ("AddMulticastDelegate","RemoveMulticastDelegate"):
        return 1 + vm_size(e["Delegate"]) + vm_size(e["DelegateToAdd"])
    if tag=="InstanceDelegate": return 13
    if tag=="StringConst": return 2+len(e["Value"].encode("ascii"))
    return {"InstanceVariable":9,"LocalVariable":9,"ObjectConst":9,"Jump":5,"FloatConst":5,
            "IntConst":5,"ByteConst":2,"True":1,"False":1,"Self":1,"IntZero":1,
            "Nothing":1,"EndOfScript":1}[tag]


def referenced_objects(node):
    if isinstance(node, list):
        for child in node:
            yield from referenced_objects(child)
    elif isinstance(node, dict):
        if node.get("$type", "").endswith("EX_ObjectConst, UAssetAPI"):
            yield node["Value"]
        for key, value in node.items():
            if key == "StackNode" or (key == "ResolvedOwner" and value < 0):
                yield value
            elif isinstance(value, (list, dict)):
                yield from referenced_objects(value)


def patch(model):
    names, imports, exports = model["NameMap"], model["Imports"], model["Exports"]
    def name(s):
        if s not in names:
            names.append(s)
        return s

    def imp(s, kind, outer=0):
        for i, v in enumerate(imports, 1):
            if (v["ObjectName"], v["ClassName"], v["OuterIndex"]) == (s, kind, outer):
                return -i
        imports.append(dict(imports[0], ObjectName=name(s), ClassName=name(kind),
                            OuterIndex=outer, ClassPackage="/Script/CoreUObject"))
        return -len(imports)

    fsd = imp("/Script/FSD", "Package")
    item = imp("Item", "Class", fsd)
    weapon = imp("AmmoDrivenWeapon", "Class", fsd)
    player = imp("PlayerCharacter", "Class", fsd)
    math = imp("KismetMathLibrary", "Class", imp("/Script/Engine", "Package"))
    engine = imp("/Script/Engine", "Package")
    system = imp("KismetSystemLibrary","Class",engine)
    gear = imp("UpgradableGearComponent","Class",fsd)
    equip = next(x for x in exports if x["ObjectName"] == "RecieveEquipped")
    cls = exports[equip["OuterIndex"] - 1]

    def op(tag, **values):
        return {"$type": "UAssetAPI.Kismet.Bytecode.Expressions.EX_"+tag+", UAssetAPI", **values}

    def field(owner, key=None):
        return {"$type": "UAssetAPI.Kismet.Bytecode.KismetPropertyPointer, UAssetAPI",
                "New": {"$type": "UAssetAPI.UnrealTypes.FFieldPath, UAssetAPI",
                        "Path": [name(key)] if key else [], "ResolvedOwner": owner}}

    def var(owner, key):
        return op("InstanceVariable", Variable=field(owner, key))

    def finish():
        return [op("Return", ReturnExpression=op("Nothing")), op("EndOfScript")]

    def register(fn, body, size, deps, parent=0):
        f = copy.deepcopy(equip)
        f.update(ObjectName=name(fn), SuperStruct=parent, SuperIndex=parent,
                 ScriptBytecode=body, ScriptBytecodeSize=size, LoadedProperties=[],
                 SerializationBeforeSerializationDependencies=[parent] if parent else [],
                 CreateBeforeSerializationDependencies=list(dict.fromkeys(deps)),
                 CreateBeforeCreateDependencies=[equip["OuterIndex"]]+([parent] if parent else []))
        if not parent:
            f["FunctionFlags"] = "FUNC_Final, FUNC_Public, FUNC_BlueprintCallable"
        exports.append(f)
        model["DependsMap"].append([])
        idx = len(exports)
        cls["FuncMap"].append([fn, idx])
        cls["Children"].insert(0, idx)
        cls["CreateBeforeSerializationDependencies"].append(idx)
        return idx

    cls_id=equip["OuterIndex"]
    shot_handler = "GK2BeginBurstRepeat"
    stop_handler = "GK2EndBurstRepeat"
    poll="GK2HoldBurstPoll"
    # All tracking data belongs to this weapon instance and is transient.
    def prop(kind, key):
        proto=next(f for e in exports for f in e.get("LoadedProperties",[])
                   if f["SerializedType"] == kind)
        return dict(proto, Name=name(key), PropertyFlags="CPF_Transient")

    repeating = "GK2Repeating"
    queued_clip="GK2QueuedClip"
    cls["LoadedProperties"].extend([prop("BoolProperty",repeating),prop("IntProperty",queued_clip)])
    def call(owner, fn, *args, static=True):
        return op("CallMath" if static else "FinalFunction",StackNode=imp(fn,"Function",owner),Parameters=list(args))
    def write(owner,key,value):
        return op("Let",Value=field(owner,key),Variable=var(owner,key),Expression=value)
    def set_repeating(value):
        return op("LetBool",VariableExpression=var(cls_id,repeating),AssignmentExpression=op(value))
    def char_value(key):
        return op("Context",ObjectExpression=var(item,"Character"),Offset=9,
                  PropertyType=0,RValuePointer=field(0),ContextExpression=var(player,key))
    def state_is(n):
        return call(math,"EqualEqual_ByteByte",var(weapon,"WeaponState"),op("ByteConst",Value=n))
    def state(n):
        return write(weapon,"WeaponState",op("ByteConst",Value=n))
    def unless(condition, target):
        return op("JumpIfNot",CodeOffset=target,BooleanExpression=condition)
    def jump(target):
        return op("Jump",CodeOffset=target)
    def emit(fn, instructions, *, result_local=None):
        # Register first: locals must reference the actual owning function.
        index = register(fn, [], 0, [])
        function = exports[index - 1]
        if result_local is not None:
            function["LoadedProperties"] = [result_local]
            result = field(index, result_local["Name"])
            instructions = [*instructions[:-1], op(
                "Let", Value=result, Variable=op("LocalVariable", Variable=result),
                Expression=instructions[-1],
            )]
        body = []
        labels = {}
        size = 0
        for ins in instructions+["end",*finish()]:
            if isinstance(ins, str):
                labels[ins] = size
            else:
                body.append(ins)
                size += vm_size(ins)
        deps=set()
        for ins in body:
            if "CodeOffset" in ins:
                ins["CodeOffset"] = labels[ins["CodeOffset"]]
            deps.update(referenced_objects(ins))
        deps.update(f["Struct"] for f in function["LoadedProperties"] if "Struct" in f)
        function.update(ScriptBytecode=body, ScriptBytecodeSize=size,
                        CreateBeforeSerializationDependencies=sorted(deps))
        return index

    # Native EAmmoWeaponState values for this game build.
    ready, reloading, burst_cycling = 1, 3, 4

    # Stop and cancel a queued burst.
    timer_name = op("StringConst", Value=poll)
    cancel_idx=emit("GK2CancelQueuedBurst",[
        # Cancel only our pending request. Once a shot spends ammo the
        # native BurstCycling state belongs to the already-started group.
        unless(state_is(burst_cycling),"clear"),
        unless(call(math,"EqualEqual_IntInt",var(weapon,"ClipCount"),var(cls_id,queued_clip)),"clear"),
        state(ready),"clear",write(cls_id,queued_clip,op("IntConst",Value=-1))])
    def cancel_pending():
        return op("LocalFinalFunction",StackNode=cancel_idx,Parameters=[])
    stop_idx=emit(stop_handler,[
        unless(var(cls_id,repeating),"end"),set_repeating("False"),
        call(system,"K2_ClearTimer",op("Self"),timer_name),cancel_pending()])
    def stop():
        return op("LocalFinalFunction",StackNode=stop_idx,Parameters=[])

    # Continue firing only when the native weapon is ready.
    emit(poll,[
        unless(var(cls_id,repeating),"end"),unless(var(item,"IsEquipped"),"stop"),
        # A sampled input/use flag can be false for one update while this
        # press is still active. Suppress fire now and sample again later.
        unless(char_value("bIsUsingItemPressed"),"wait"),unless(char_value("CanUseItem"),"wait"),
        unless(call(math,"Greater_IntInt",var(weapon,"ClipCount"),op("IntZero")),"stop"),
        unless(state_is(reloading),"available"),jump("stop"),"available",
        # The native shot event already confirmed the first discharge.
        # Ready follows the native post-burst cooldown.
        unless(state_is(ready),"end"),
        write(cls_id,queued_clip,var(weapon,"ClipCount")),state(burst_cycling),jump("end"),
        "wait",cancel_pending(),jump("end"),"stop",stop()])

    # Start repeating on the first shot from the matching overclock.
    oc=next(-i for i,e in enumerate(imports,1) if e["ObjectName"]=="OC_AssaultRifle_BurstFire"
            and e["ClassName"]=="OverclockUpgrade")
    equipped_oc=call(gear,"GetEquippedOverclock",op("Self"),op("ObjectConst",Value=cls_id))
    handle=prop("StructProperty","GK2TimerResult")
    handle.update(Struct=imp("TimerHandle","ScriptStruct",engine),ElementSize=8,PropertyFlags="CPF_None")
    # This samples readiness, not time between shots. Keep it shorter than
    # one frame even at 240 Hz; the native weapon still owns its cooldown.
    timer=call(system,"K2_SetTimer",op("Self"),timer_name,op("FloatConst",Value=1/256),
               op("True"),op("FloatConst",Value="+0"),op("FloatConst",Value="+0"))
    emit(shot_handler,[
        unless(var(cls_id,repeating),"idle"),jump("end"),"idle",
        unless(var(item,"IsEquipped"),"end"),unless(char_value("bIsUsingItemPressed"),"end"),
        unless(call(item,"IsLocallyControlled",static=False),"end"),
        unless(call(math,"EqualEqual_ObjectObject",equipped_oc,op("ObjectConst",Value=oc)),"end"),
        set_repeating("True"),write(cls_id,queued_clip,op("IntConst",Value=-1)),
        timer], result_local=handle)

    # A new magazine can be filled after an input edge. Only an actual
    # discharge starts repeating, and both release and reload end it.
    bindings = [(var(weapon, "OnShotFiredEvent"), shot_handler),
                (var(weapon, "OnReloadingEvent"), stop_handler),
                (char_value("OnFireReleased"), stop_handler)]

    def bindings_for(operation):
        return [op(operation, Delegate=target,
                   DelegateToAdd=op("InstanceDelegate", FunctionName=name(callback)))
                for target, callback in bindings]

    stock = equip["ScriptBytecode"]
    if len(stock) != 3 or equip["ScriptBytecodeSize"] != 18:
        raise ValueError("Unexpected stock equip function")
    # Remove first so repeated equips never stack input listeners.
    detach = bindings_for("RemoveMulticastDelegate")
    setup = detach + bindings_for("AddMulticastDelegate")
    equip["ScriptBytecode"] = stock[:-2]+setup+stock[-2:]
    equip["ScriptBytecodeSize"] += sum(map(vm_size, setup))
    equip["CreateBeforeSerializationDependencies"] += [x for x in (item,player,weapon) if x not in equip["CreateBeforeSerializationDependencies"]]
    cleanup = [stop(), *detach, *finish()]
    register("RecieveUnequipped",cleanup,sum(map(vm_size, cleanup)),[item,player,weapon,stop_idx],
             imp("RecieveUnequipped","Function",item))
    model["NamesReferencedFromExportDataCount"] = len(names)
    return model


if __name__ == "__main__":
    action, src, dst = sys.argv[1:]
    expected = patch(json.loads(Path(src).read_text(encoding="utf-8-sig")))
    if action == "patch":
        Path(dst).write_text(json.dumps(expected, ensure_ascii=False),encoding="utf-8")
    elif action == "verify":
        actual = json.loads(Path(dst).read_text(encoding="utf-8-sig"))
        if expected["Imports"] != actual["Imports"] or len(expected["Exports"]) != len(actual["Exports"]):
            raise ValueError("Imports or export count mismatch")
        for a,b in zip(expected["Exports"], actual["Exports"]):
            for key in ("ObjectName","Data","FuncMap","Children","LoadedProperties","ScriptBytecodeSize",
                        "ScriptBytecode","CreateBeforeSerializationDependencies"):
                if a.get(key) != b.get(key):
                    raise ValueError(f"{a['ObjectName']}: {key} mismatch ({a.get(key)} != {b.get(key)})")
    else:
        raise ValueError(action)
