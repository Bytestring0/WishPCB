// Only run on a disposable copy. Force a copper collision between H1.2 and H1.3.
const e = eda.dmt_EditorControl;
let board;
for (let i=0; i<40; i++) {
    if (await eda.dmt_Project.waitForReady(undefined,1500)) {
        board = (await eda.dmt_Board.getAllBoardsInfo())?.[0];
        if (board?.pcb) break;
    }
    await new Promise(resolve => setTimeout(resolve,500));
}
const tab = await e.openDocument(board.pcb.uuid);
if (!tab || !await e.waitForDocumentReady(tab) || !await e.activateDocument(tab)) throw Error("not ready");
const before = await eda.pcb_Drc.checkDetailed();
const trace = await eda.pcb_PrimitiveLine.create("MID",1,0,100,100,100,10);
const id = trace.getState_PrimitiveId();
const fault = await eda.pcb_Drc.checkDetailed();
if (!await eda.pcb_PrimitiveLine.delete(id)) throw Error("rollback failed");
const restored = await eda.pcb_Drc.checkDetailed();
return {id,before,fault,restored};
