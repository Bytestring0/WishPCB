// Capability probe on a disposable local project. No order or upload methods.
const tree = eda.dmt_Project, editor = eda.dmt_EditorControl;
let board;
for (let i = 0; i < 40; ++i) {
    if (await tree.waitForReady(undefined, 1500)) {
        const boards = await eda.dmt_Board.getAllBoardsInfo();
        if (boards?.length === 1 && boards[0].pcb?.uuid === __CLI__.args.pcb) {
            board = boards[0];
            break;
        }
    }
    await new Promise(r => setTimeout(r, 500));
}
if (!board) throw Error("No matching single-board project");
const tab = await editor.openDocument(board.pcb.uuid);
if (!tab || !await editor.waitForDocumentReady(tab) || !await editor.activateDocument(tab))
    throw Error("PCB not ready");
const dfm = await eda.pcb_Dfm.getDfmAvailability();
const drc = await eda.pcb_Drc.checkDetailed();
if (drc.state !== "passed" || drc.totalCount !== 0 || drc.failedItems !== 0 ||
    !Array.isArray(drc.violations) || drc.violations.length)
    throw Error("PCB DRC failed or incomplete");
const refs = (await eda.pcb_PrimitiveComponent.getAll()).map(c => c.getState_Designator()).sort();
const focus = {};
try {
    const [target] = await eda.pcb_PrimitiveLine.getAll();
    if (target) {
        const select = eda.pcb_SelectControl, id = target.getState_PrimitiveId();
        focus.net = target.getState_Net();
        focus.id = id;
        focus.selected = await select.doSelectPrimitives([id]);
        focus.readBack = (await select.getAllSelectedPrimitives_PrimitiveId()).includes(id);
        focus.viewport = await editor.zoomToSelectedPrimitives(tab);
        focus.cleared = await select.clearSelected();
        focus.highlight = await eda.pcb_Net.highlightNet(focus.net);
        focus.restored = await eda.pcb_Net.unhighlightNet(focus.net);
    }
} catch (e) { focus.error = String(e.message); }
const m = eda.pcb_ManufactureData;
async function bytes(file) {
    if (!file?.size || file.size > 2000000) throw Error("Missing or oversized probe export");
    return Array.from(new Uint8Array(await file.arrayBuffer()));
}
const bom = await bytes(await m.getBomFile("bom", "csv"));
const cpl = await bytes(await m.getPickAndPlaceFile("placement", "csv", "mm"));
const gerber = await bytes(await m.getGerberFile("fab"));
return {focus, dfm, drc, refs, bom, cpl, gerber};

