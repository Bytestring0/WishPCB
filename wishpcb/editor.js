// Executed only by lceda-pro invoke. Input contains validated data, never source.
const {action, spec} = __CLI__.args;
function ensure(ok, msg) { if (!ok) throw new Error(msg); }
function unwrap(r) { ensure(r.ok, JSON.stringify(r.error)); return r.value; }
const editor = eda.dmt_EditorControl;
async function open(id) {
    const tab = await editor.openDocument(id);
    ensure(tab && await editor.waitForDocumentReady(tab) && await editor.activateDocument(tab), "tab not ready");
}
let ready = false;
for (let i=0; i<30 && !ready; i++) {
    ready = await eda.dmt_Project.waitForReady(undefined,2000);
    if (!ready) await new Promise(resolve => setTimeout(resolve,500));
}
ensure(ready,"project not ready");
let boards;
for (let i=0; i<25; i++) {
    boards = await eda.dmt_Board.getAllBoardsInfo();
    if (boards?.[0]?.schematic?.page?.length && boards[0].pcb) break;
    await new Promise(resolve => setTimeout(resolve,500));
}
ensure(boards.length === 1 && boards[0].schematic.page.length === 1, "expected one board and one page " + JSON.stringify(boards));
const b = boards[0], s = b.schematic;
if (spec.pcbUuid) ensure(b.pcb.uuid === spec.pcbUuid, "wrong PCB document");
const scope = {projectId:b.parentProjectUuid, schematicName:s.name, pageName:s.page[0].name};

function topology(raw) {
    const entries = Object.values(JSON.parse(raw).components);
    const nets = {};
    for (const c of entries) {
        const ref = c.props.Designator;
        ensure(ref && !(ref in nets), "duplicate designator");
        nets[ref] = Object.fromEntries(Object.entries(c.pinInfoMap).map(([n,p]) => [n,p.net]));
    }
    return nets;
}

async function divider() {
        let found;
    for (let i=0; i<8; i++) {
        found = await eda.lib_Device.getByLcscIds([spec.part.code, spec.header]);
        if (found?.filter(v=>v?.uuid).length === 2) break;
        await new Promise(resolve => setTimeout(resolve,1000));
    }
    const bom = {}, pins = {};
    for (const [ref,code,x,y,rotation] of [
        ["R1",spec.part.code,440,680,90], ["R2",spec.part.code,440,560,90], ["H1",spec.header,640,620,0]
    ]) {
        const d = found.find(item => item?.otherProperty?.["Supplier Part"] === code);
        ensure(d?.uuid && d.footprintUuid && d.symbolUuid, "missing device " + code);
        const prop = d.otherProperty;
        if (ref !== "H1") {
            ensure(prop["Supplier Footprint"] === spec.part.package && prop.Value === spec.part.value,
                   "part value or footprint changed " + JSON.stringify([prop.Value,prop["Supplier Footprint"]]));
            if (spec.assembly === "basic") ensure(prop["JLCPCB Part Class"] === "Basic Part", "not basic");
        }
        bom[ref] = {code, name:d.name, value:prop.Value, package:prop["Supplier Footprint"],
                    device:d.uuid, symbol:d.symbolUuid, footprint:d.footprintUuid, tier:prop["JLCPCB Part Class"]};
        const item = unwrap(await eda.sch_SourcePrimitiveComponent.add({
            ...scope,libraryUuid:d.libraryUuid,name:d.name,x,y,designator:ref,rotation
        }));
        ensure(item.designator === ref, "unexpected designator");
        for (const p of unwrap(await eda.sch_SourcePin.getGeometry({...scope,primitiveId:item.primitiveId})))
            pins[ref+"."+p.pinNumber] = [p.x,p.y];
    }
    for (const [net,line] of [
        ["SENSE_IN",[...pins["R1.2"],440,730,580,730,580,630,...pins["H1.1"]]],
        ["MID",[...pins["R1.1"],440,620,...pins["R2.2"]]],
        ["MID",[440,620,...pins["H1.2"]]],
        ["REF_LOW",[...pins["R2.1"],440,510,580,510,580,610,...pins["H1.3"]]]
    ]) unwrap(await eda.sch_SourcePrimitiveWire.add({...scope,net,line}));
    ensure((await eda.sch_Document.waitForAllDocsConsistent()).ok, "schematic rebuild failed");
    ensure(await eda.sch_Document.save(), "schematic save failed");
    unwrap(await eda.sch_SourceDocument.waitForPersistReady({projectId:scope.projectId}));
    return bom;
}

const components = eda.pcb_PrimitiveComponent, traces = eda.pcb_PrimitiveLine;
async function readPads() {
    const pads = {};
    for (const c of await components.getAll()) {
        for (const p of await c.getAllPins()) {
            pads[c.getState_Designator()+"."+p.getState_PadNumber()] =
                [p.getState_X(),p.getState_Y(),p.getState_Net()];
        }
    }
    return pads;
}

async function layout() {
    ensure((await components.getAll()).length === 0, "expected empty PCB");
    const shape = eda.pcb_MathPolygon.createPolygon(spec.outline);
    ensure(shape && await eda.pcb_PrimitivePolyline.create("",11,shape,4), "board outline failed");
    ensure(await eda.pcb_Document.importChanges(s.uuid,true), "import failed");
    const positions = {H1:[0,100,0],R1:[-100,-170,180],R2:[100,-170,180]};
    for (const c of await components.getAll()) {
        const [x,y,rotation] = positions[c.getState_Designator()];
        await components.modify(c.getState_PrimitiveId(),{x,y,rotation});
    }
    const pads = await readPads();
    const at = key => pads[key].slice(0,2);
    for (const [key,sign] of [["R1.2",-1],["R2.1",1]]) {
        const [x,y,net] = pads[key];
        const header = at(sign < 0 ? "H1.1" : "H1.3");
        await route(net,[header,[header[0],-50],[x,-50-Math.abs(header[0]-x)],[x,y]]);
    }
    await route("MID",[at("H1.2"),[0,-170]]);
    await route("MID",[at("R1.1"),[0,-170],at("R2.2")]);
}
async function route(net,points) {
    for (let i=1;i<points.length;i++)
        ensure(await traces.create(net,1,...points[i-1],...points[i],10), "trace failed");
}

if (action === "build") {
    await open(s.page[0].uuid);
    const bom = await divider();
    await open(b.pcb.uuid);
    await layout();
    ensure(await eda.pcb_Document.save(), "PCB save failed");
    return {bom};
}
if (action === "patch_width") {
    await open(b.pcb.uuid);
    ensure(spec.pcbUuid && Number.isSafeInteger(spec.width_nm) && spec.width_nm > 0, "bad patch");
    const source = new Map((await traces.getAll()).map(t => [t.getState_PrimitiveId(), t]));
    const requested = new Map(spec.before_nm);
    ensure(requested.size > 0 && requested.size === spec.before_nm.length, "bad target set");
    for (const [id, previous] of requested) {
        const t = source.get(id);
        ensure(t && t.getState_Net() === spec.net && t.getState_PrimitiveLock() === false &&
            Math.round(t.getState_LineWidth() * 25400) === previous, "stale or locked target " + id);
    }
    for (const id of requested.keys())
        await traces.modify(id, {lineWidth: spec.width_nm / 25400});
    ensure(await eda.pcb_Document.save(), "PCB save failed");
    return {changed: [...requested.keys()]};
}
if (action === "widen") {
    await open(b.pcb.uuid);
    const selected = (await traces.getAll()).filter(t => t.getState_Net() === spec.net);
    ensure(selected.length && selected.every(t => !t.getState_PrimitiveLock() &&
        t.getState_LineWidth() < spec.width_mil), "cannot widen");
    const changed = selected.map(t => t.getState_PrimitiveId());
    for (const id of changed) await traces.modify(id,{lineWidth:spec.width_mil});
    ensure(await eda.pcb_Document.save(), "PCB save failed");
    return {changed};
}
ensure(action === "verify", "unknown action");
await open(s.page[0].uuid);
ensure((await eda.sch_Document.waitForAllDocsConsistent()).ok,"canvas stale");
const sch = topology(await eda.sch_Netlist.getNetlist());
const erc = await eda.sch_Drc.check(true,false,true);
await open(b.pcb.uuid);
const pcb = topology(await eda.pcb_Net.getNetlist());
const pads = await readPads();
const lines = (await traces.getAll()).map(t => ({
    id:t.getState_PrimitiveId(), net:t.getState_Net(), width:t.getState_LineWidth(),
    locked:t.getState_PrimitiveLock(), layer:t.getState_Layer(), from:[t.getState_StartX(),t.getState_StartY()], to:[t.getState_EndX(),t.getState_EndY()]
}));
const outlines = (await eda.pcb_PrimitivePolyline.getAll(undefined,11)).map(p => p.getState_Polygon().getSource());
const drc = await eda.pcb_Drc.checkDetailed();
return {sch,erc,pcb,pads,lines,outlines,drc};
