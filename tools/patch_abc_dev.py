#!/usr/bin/env python3
"""
Apply the SymLift-IC3 v7 patches to abc_dev.
Always restores the 6 touched files from frozen abc_exp first for 100% idempotent patching.
"""
import argparse
import os
import shutil
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--exp", type=Path,
    default=os.getenv("SYMLIFT_ABC_EXP", os.getenv("ABC_EXP_DIR", Path(__file__).resolve().parents[1] / "sources/abc_exp")),
    help="frozen ABC source tree (default override: SYMLIFT_ABC_EXP)",
)
parser.add_argument(
    "--dev", type=Path,
    default=os.getenv("SYMLIFT_ABC_DEV", os.getenv("ABC_DEV_DIR", Path(__file__).resolve().parents[1] / "sources/abc_dev")),
    help="development ABC source tree (default override: SYMLIFT_ABC_DEV)",
)
args = parser.parse_args()
EXP, DEV = args.exp, args.dev
if EXP.resolve() == DEV.resolve():
    parser.error("--exp and --dev must use separate source trees")

TOUCHED = [
    "src/proof/pdr/pdr.h",
    "src/proof/pdr/pdrInt.h",
    "src/proof/pdr/pdrMan.c",
    "src/proof/pdr/pdrSat.c",
    "src/proof/pdr/pdrCore.c",
    "src/base/abci/abc.c",
]

for rel in TOUCHED:
    shutil.copy2(EXP / rel, DEV / rel)


def replace_once(path: Path, old: str, new: str):
    txt = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    old_n = old.replace("\r\n", "\n")
    new_n = new.replace("\r\n", "\n")
    n = txt.count(old_n)
    if n == 0 and "// p->vEquivActMap = Vec_IntStart" in old_n:
        # The frozen local checkout comments these two legacy allocations out.
        old_n = old_n.replace("// p->vEquivAct", "p->vEquivAct")
        n = txt.count(old_n)
    if n != 1:
        raise RuntimeError(f"{path}: expected 1 match, got {n} for snippet:\n{old_n[:240]}")
    path.write_text(txt.replace(old_n, new_n, 1), encoding="utf-8")


# -------------------------------------------------------------------------
# 1. pdr.h: add -O (OSRI), -W (Multi-Rel CP-Lift), -K (CTL-Lift)
# -------------------------------------------------------------------------
replace_once(
    DEV / "src/proof/pdr/pdr.h",
    """  int fIncrPred;                        // Silence all predicate variables and release them incrementally        
  char *pInvFileName;                   // invariable file name""",
    """  int fIncrPred;                        // Silence all predicate variables and release them incrementally        
  int fOrbitInd;                        // SymLift M1 (-O): Orbit-strengthened relative induction
  int fWitnessLift;                     // SymLift M2 (-W): Multi-relational witness-pruned & core-minimized predicate lifting
  int fCtlLift;                         // SymLift M3 (-K): Co-inductive CTL-guided recursive predicate lifting
  int fAccc;                            // SymLift M4 (-A): Automorphic Transition Congruence Closure
  int fWordGfp;                         // SymLift M5 (-U): Co-inductive Tarski Word-Predicate GFP Closure
  char *pInvFileName;                   // invariable file name""",
)

# -------------------------------------------------------------------------
# 2. pdrInt.h: multi-relational maps, s_live, diagnostics
# -------------------------------------------------------------------------
replace_once(
    DEV / "src/proof/pdr/pdrInt.h",
    """    int nPCubes; // the number of cubes strengthened with predicates
    int nMaxPred; // The maximum number of predicates in a cube""",
    """    int nPCubes; // the number of cubes strengthened with predicates
    int nMaxPred; // The maximum number of predicates in a cube
    // SymLift-IC3 v3 multi-relational maps & diagnostics
    Vec_Int_t *vNzMap;       // latch -> v_nz predicate latch id (or -1)
    Vec_Int_t *vNcomplMap;   // latch -> v_ncompl predicate latch id (or -1)
    Vec_Int_t *vNeqPartner;  // latch -> partner latch for v_neq (defaults to vSymMap[r], cross-word in v4!)
    Vec_Int_t *vNcPartner;   // latch -> partner latch for v_ncompl (defaults to vSymMap[r], cross-word in v4!)
    Vec_Int_t *vIsAnyPred;   // latch -> 0=orig, 1=neq, 2=nz, 3=ncompl, 4=s_live
    Vec_Wec_t *vNzBits;      // latch(pred_nz) -> Vec_Int of member word bit latches
    int iLiveReg;            // s_live observer latch id (or -1 if not present)
    int nNzPredicates;
    int nNcomplPredicates;
    unsigned long long rescueEpoch;
    int nOrbitAdded;
    int nLiftTries;
    int nLiftSucc;
    int nLiftNeq;
    int nLiftNz;
    int nLiftNcompl;
    int nLiftRegenDrops;
    int nWitnessPruned;
    int nCtlAttempts;
    int nCtlBlocked;
    int nCtlRescued;
    int nCtlDepth;
    Vec_Int_t *vPredSucc;
    Vec_Int_t *vPredFail;
    // SymLift-IC3 M4 (-G): Automorphic Transition Congruence Closure (ACCC)
    Vec_Int_t *vAcccPredToRule; // v_neq latch -> rule index (or -1)
    Vec_Wec_t *vAcccNeqDeps;    // rule index -> dependent v_neq latches
    Vec_Wec_t *vAccc1bA;        // rule index -> 1-bit pair latch A
    Vec_Wec_t *vAccc1bB;        // rule index -> 1-bit pair latch B
    Vec_Wec_t *vAcccWordDone;   // solver k -> Vec_Int of word rules already asserted
    Vec_Wec_t *vAcccBitDone;    // solver k -> Vec_Int of bit latches already asserted
    // Mux-ACCC: Write-enable split congruence (en1 & en2 & data_eq => w1'==w2', ~en1 & ~en2 & w_eq => w1'==w2')
    Vec_Int_t *vMuxPredToRule;  // v_neq latch -> mux rule index (or -1)
    Vec_Ptr_t *vMuxEn1;         // mux rule -> Aig_Obj_t* (possibly complemented)
    Vec_Ptr_t *vMuxEn2;         // mux rule -> Aig_Obj_t* (possibly complemented)
    Vec_Wec_t *vMuxNeqDeps;     // mux rule -> dependent v_neq latches of write-data cone ONLY
    Vec_Wec_t *vMux1bA;         // mux rule -> 1-bit pair latch A of write-data cone ONLY
    Vec_Wec_t *vMux1bB;         // mux rule -> 1-bit pair latch B of write-data cone ONLY
    Vec_Wec_t *vMuxWordDone;    // solver k -> Vec_Int of mux word rules already asserted
    Vec_Wec_t *vMuxBitDone;     // solver k -> Vec_Int of mux bit latches already asserted
    int nAcccRules;
    int nMuxAcccRules;
    int nAcccClauses;
    abctime tInternalInv;
    int nWordGfpCalls;
    int nWordGfpSucc;
    int nWordGfpClauses;""",
)

replace_once(
    DEV / "src/proof/pdr/pdrInt.h",
    """extern Pdr_Set_t *Pdr_ManSymmetricCube(Pdr_Man_t *p, Pdr_Set_t *pCube);""",
    """extern Pdr_Set_t *Pdr_ManSymmetricCube(Pdr_Man_t *p, Pdr_Set_t *pCube);
extern int Pdr_ManEvalLiFromSat(Pdr_Man_t *p, int k, int regId);
extern void Pdr_ManEnsureAcccForCube(Pdr_Man_t *p, int k, Pdr_Set_t *pCube);""",
)

# -------------------------------------------------------------------------
# 3. pdrMan.c: parse both legacy 4/6-col .relation and v3 multi-relational .relation
# -------------------------------------------------------------------------
replace_once(
    DEV / "src/proof/pdr/pdrMan.c",
    "int Pdr_ManReadRelations(char *pFileName, Aig_Man_t *pAig, Pdr_Man_t *p)",
    """// Mirror an AIG edge without rewriting it. The AND table compares signed,
// canonically ordered fanins exactly. NULL means the cone was not certified.
static Aig_Obj_t * Pdr_ManAcccMirror( Aig_Man_t * pAig, Vec_Ptr_t * vMirror, Aig_Obj_t * pLit )
{
    Aig_Obj_t * pObj = Aig_Regular(pLit);
    Aig_Obj_t * pMapped = (Aig_Obj_t *)Vec_PtrEntry(vMirror, Aig_ObjId(pObj));
    if ( pMapped == NULL && Aig_ObjIsAnd(pObj) )
    {
        Aig_Obj_t * pLeft = Pdr_ManAcccMirror(pAig, vMirror, Aig_ObjChild0(pObj));
        Aig_Obj_t * pRight = Pdr_ManAcccMirror(pAig, vMirror, Aig_ObjChild1(pObj));
        if ( pLeft && pRight && Aig_Regular(pLeft) != Aig_Regular(pRight) )
            pMapped = Aig_TableLookup(pAig, Aig_ObjCreateGhost(pAig, pLeft, pRight, AIG_OBJ_AND));
        Vec_PtrWriteEntry(vMirror, Aig_ObjId(pObj), pMapped ? pMapped : Aig_Not(Aig_ManConst1(pAig)));
    }
    if ( pMapped == NULL || pMapped == Aig_Not(Aig_ManConst1(pAig)) )
        return NULL;
    return Aig_NotCond(pMapped, Aig_IsComplement(pLit));
}

int Pdr_ManReadRelations(char *pFileName, Aig_Man_t *pAig, Pdr_Man_t *p)""",
)

replace_once(
    DEV / "src/proof/pdr/pdrMan.c",
    """    char line[256];
    if (fgets(line, sizeof(line), pFile) == NULL)
    {
        perror("Error reading the first line");
        fclose(pFile);
        return -1;
    }
    p->vSymMap = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vEquivMap = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vPredicateScore = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vEqInitScore = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vPredicateRegCnt = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vEqInitRegCnt = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vEqinitMap = Vec_IntStart(Aig_ManRegNum(pAig));
    // p->vEquivActMap = Vec_IntStart(Aig_ManRegNum(pAig));
    // p->vEquivActUsed = Vec_IntStart(Aig_ManRegNum(pAig));

    p->nEqinitPredicates = 0;
    while (fgets(line, sizeof(line), pFile))
    {
        sscanf(line, "%d %d %d %d", &flop, &symmetry, &predicate, &eqinitPredicate);
        // printf("flop: %d, symmetry: %d, predicate: %d, eqinit %d\\n", flop, symmetry, predicate, eqinitPredicate);
        p->vSymMap->pArray[flop] = symmetry;
        p->vEquivMap->pArray[flop] = predicate;
        if (predicate != -1){
            Vec_IntAddToEntry(p->vPredicateRegCnt, predicate, 1);
            // static scoring based on reg count for now
            Vec_IntAddToEntry(p->vPredicateScore, predicate, 1);
        }
        p->vEqinitMap->pArray[flop] = eqinitPredicate;
        if (eqinitPredicate != -1){
            p->nEqinitPredicates++;
            Vec_IntAddToEntry(p->vEqInitRegCnt, eqinitPredicate, 1);
            // static scoring based on reg count for now
            Vec_IntAddToEntry(p->vEqInitScore, eqinitPredicate, 1);
        }
    }""",
    """    char line[1024];
    int isV3 = 0, isV4 = 0, hasStructuralAccc = 0;
    int nPis = Saig_ManPiNum(pAig);
    Vec_Int_t *vSymPi;
    int nzPred, ncomplPred, neqPartner, ncPartner;
    if (fgets(line, sizeof(line), pFile) == NULL)
    {
        perror("Error reading the first line");
        fclose(pFile);
        return -1;
    }
    p->vSymMap = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vEquivMap = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vPredicateScore = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vEqInitScore = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vPredicateRegCnt = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vEqInitRegCnt = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vEqinitMap = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vNzMap = Vec_IntStartFull(Aig_ManRegNum(pAig));
    p->vNcomplMap = Vec_IntStartFull(Aig_ManRegNum(pAig));
    p->vNeqPartner = Vec_IntStartFull(Aig_ManRegNum(pAig));
    p->vNcPartner = Vec_IntStartFull(Aig_ManRegNum(pAig));
    p->vIsAnyPred = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vNzBits = Vec_WecStart(Aig_ManRegNum(pAig));
    p->vPredSucc = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vPredFail = Vec_IntStart(Aig_ManRegNum(pAig));
    p->vAcccPredToRule = Vec_IntStartFull(Aig_ManRegNum(pAig));
    p->vAcccNeqDeps = Vec_WecAlloc(64);
    p->vAccc1bA = Vec_WecAlloc(64);
    p->vAccc1bB = Vec_WecAlloc(64);
    p->vAcccWordDone = Vec_WecAlloc(64);
    p->vAcccBitDone = Vec_WecAlloc(64);
    p->vMuxPredToRule = Vec_IntStartFull(Aig_ManRegNum(pAig));
    p->vMuxEn1 = Vec_PtrAlloc(64);
    p->vMuxEn2 = Vec_PtrAlloc(64);
    p->vMuxNeqDeps = Vec_WecAlloc(64);
    p->vMux1bA = Vec_WecAlloc(64);
    p->vMux1bB = Vec_WecAlloc(64);
    p->vMuxWordDone = Vec_WecAlloc(64);
    p->vMuxBitDone = Vec_WecAlloc(64);
    p->nAcccRules = 0;
    p->nMuxAcccRules = 0;
    p->nAcccClauses = 0;
    vSymPi = Vec_IntStartFull(nPis);
    p->iLiveReg = -1;
    p->nNzPredicates = 0;
    p->nNcomplPredicates = 0;

    if (line[0] == '#' && (strstr(line, "symlift_v3") != NULL || strstr(line, "symlift_v4") != NULL))
    {
        isV3 = 1;
        if (strstr(line, "symlift_v4") != NULL) isV4 = 1;
        hasStructuralAccc = strstr(line, " accc_structural=1") != NULL;
        char *sl = strstr(line, "s_live=");
        if (sl != NULL)
        {
            int liveId = atoi(sl + 7);
            if (liveId >= 0 && liveId < Aig_ManRegNum(pAig))
            {
                p->iLiveReg = liveId;
                Vec_IntWriteEntry(p->vIsAnyPred, liveId, 4);
            }
        }
    }

    p->nEqinitPredicates = 0;
    while (fgets(line, sizeof(line), pFile))
    {
        if (strncmp(line, "# sym_pi ", 9) == 0)
        {
            int pi, partner, previous;
            if (hasStructuralAccc && sscanf(line + 9, "%d %d", &pi, &partner) == 2 &&
                pi >= 0 && pi < nPis && partner >= 0 && partner < nPis)
            {
                previous = Vec_IntEntry(vSymPi, pi);
                Vec_IntWriteEntry(vSymPi, pi, (previous == -1 || previous == partner) ? partner : -2);
            }
            continue;
        }
        // Relations produced by older, support-only generators cannot enable ACCC.
        if (hasStructuralAccc && strncmp(line, "# accc ", 7) == 0)
        {
            char *tok = strtok(line + 7, " \\t\\r\\n");
            if (tok != NULL)
            {
                int qW = atoi(tok);
                tok = strtok(NULL, " \\t\\r\\n");
                int nNeq = tok ? atoi(tok) : 0;
                int rIdx = p->nAcccRules++;
                Vec_WecPushLevel(p->vAcccNeqDeps);
                Vec_WecPushLevel(p->vAccc1bA);
                Vec_WecPushLevel(p->vAccc1bB);
                if (qW >= 0 && qW < Aig_ManRegNum(pAig))
                    Vec_IntWriteEntry(p->vAcccPredToRule, qW, rIdx);
                for (int ai = 0; ai < nNeq; ai++)
                {
                    tok = strtok(NULL, " \\t\\r\\n");
                    if (tok) Vec_WecPush(p->vAcccNeqDeps, rIdx, atoi(tok));
                }
                tok = strtok(NULL, " \\t\\r\\n");
                int n1b = tok ? atoi(tok) : 0;
                for (int ai = 0; ai < n1b; ai++)
                {
                    char *ta = strtok(NULL, " \\t\\r\\n");
                    char *tb = strtok(NULL, " \\t\\r\\n");
                    if (ta && tb)
                    {
                        Vec_WecPush(p->vAccc1bA, rIdx, atoi(ta));
                        Vec_WecPush(p->vAccc1bB, rIdx, atoi(tb));
                    }
                }
            }
            continue;
        }
        if (line[0] == '#' || strncmp(line, "latch", 5) == 0 || line[0] == '\\n' || line[0] == '\\r')
            continue;
        nzPred = -1;
        ncomplPred = -1;
        neqPartner = -1;
        ncPartner = -1;
        if (isV4)
        {
            if (sscanf(line, "%d %d %d %d %d %d %d %d", &flop, &symmetry, &predicate, &eqinitPredicate, &nzPred, &ncomplPred, &neqPartner, &ncPartner) < 8)
                continue;
        }
        else if (isV3)
        {
            if (sscanf(line, "%d %d %d %d %d %d", &flop, &symmetry, &predicate, &eqinitPredicate, &nzPred, &ncomplPred) < 6)
                continue;
            neqPartner = symmetry;
            ncPartner = symmetry;
        }
        else
        {
            if (sscanf(line, "%d %d %d %d", &flop, &symmetry, &predicate, &eqinitPredicate) < 4)
                continue;
            neqPartner = symmetry;
            ncPartner = symmetry;
        }
        assert(flop >= 0 && flop < Aig_ManRegNum(pAig));
        p->vSymMap->pArray[flop] = symmetry;
        p->vEquivMap->pArray[flop] = predicate;
        Vec_IntWriteEntry(p->vNeqPartner, flop, (neqPartner >= 0) ? neqPartner : symmetry);
        Vec_IntWriteEntry(p->vNcPartner, flop, (ncPartner >= 0) ? ncPartner : symmetry);
        if (predicate != -1)
        {
            Vec_IntAddToEntry(p->vPredicateRegCnt, predicate, 1);
            Vec_IntAddToEntry(p->vPredicateScore, predicate, 1);
            Vec_IntWriteEntry(p->vIsAnyPred, predicate, 1);
        }
        p->vEqinitMap->pArray[flop] = eqinitPredicate;
        if (eqinitPredicate != -1)
        {
            p->nEqinitPredicates++;
            Vec_IntAddToEntry(p->vEqInitRegCnt, eqinitPredicate, 1);
            Vec_IntAddToEntry(p->vEqInitScore, eqinitPredicate, 1);
        }
        if (nzPred != -1 && nzPred < Aig_ManRegNum(pAig))
        {
            Vec_IntWriteEntry(p->vNzMap, flop, nzPred);
            Vec_WecPush(p->vNzBits, nzPred, flop);
            if (Vec_IntEntry(p->vIsAnyPred, nzPred) == 0)
            {
                Vec_IntWriteEntry(p->vIsAnyPred, nzPred, 2);
                p->nNzPredicates++;
            }
        }
        if (ncomplPred != -1 && ncomplPred < Aig_ManRegNum(pAig))
        {
            Vec_IntWriteEntry(p->vNcomplMap, flop, ncomplPred);
            if (Vec_IntEntry(p->vIsAnyPred, ncomplPred) == 0)
            {
                Vec_IntWriteEntry(p->vIsAnyPred, ncomplPred, 3);
                p->nNcomplPredicates++;
            }
        }
    }
    // Mux-ACCC detector: for each ACCC-certified word qW, check if every bit is ITE(en, data, lo)
    if (p->pPars->fAccc && p->nAcccRules > 0)
    {
        int qW, b;
        int nRegs = Aig_ManRegNum(pAig);
        Vec_Ptr_t *vMirror = Vec_PtrStart(Aig_ManObjNumMax(pAig));
        Aig_Obj_t *pConst = Aig_ManConst1(pAig);
        Vec_PtrWriteEntry(vMirror, Aig_ObjId(pConst), pConst);
        for (b = 0; b < nPis; b++)
            if (Vec_IntEntry(vSymPi, b) == b)
            {
                Aig_Obj_t *pPi = Aig_ManCi(pAig, b);
                Vec_PtrWriteEntry(vMirror, Aig_ObjId(pPi), pPi);
            }
        for (b = 0; b < nRegs; b++)
        {
            int sb = Vec_IntEntry(p->vSymMap, b);
            if (sb >= 0 && sb < nRegs && Vec_IntEntry(p->vSymMap, sb) == b)
                Vec_PtrWriteEntry(vMirror, Aig_ObjId(Saig_ManLo(pAig, b)), Saig_ManLo(pAig, sb));
        }
        for (qW = 0; qW < nRegs; qW++)
        {
            if (Vec_IntEntry(p->vAcccPredToRule, qW) < 0)
                continue;
            Aig_Obj_t *en1 = NULL, *en2 = NULL, *rst1 = NULL, *rst2 = NULL;
            Vec_Ptr_t *vF1 = Vec_PtrAlloc(64);
            Vec_Ptr_t *vF2 = Vec_PtrAlloc(64);
            int allOk = 1, nBits = 0;
            for (b = 0; b < nRegs && allOk; b++)
            {
                if (Vec_IntEntry(p->vEquivMap, b) != qW) continue;
                int sb = Vec_IntEntry(p->vSymMap, b);
                if (sb < 0 || sb >= nRegs || sb == b || Vec_IntEntry(p->vSymMap, sb) != b ||
                    Vec_IntEntry(p->vEquivMap, sb) != qW || Vec_IntEntry(p->vNeqPartner, b) != sb)
                    { allOk = 0; break; }
                if (sb < b) continue;
                nBits++;
                int side;
                for (side = 0; side < 2; side++)
                {
                    int rr = (side == 0) ? b : sb;
                    Aig_Obj_t *pLo = Saig_ManLo(pAig, rr);
                    Aig_Obj_t *pNxt = Aig_ObjChild0(Saig_ManLi(pAig, rr));
                    Aig_Obj_t *pRoot = pNxt, *pRst = NULL;
                    Aig_Obj_t *pEn = NULL, *pData = NULL;
                    for (int pass = 0; pass < 2 && pEn == NULL; pass++)
                    {
                        if (pass == 1)
                        {
                            if (Aig_IsComplement(pNxt) || !Aig_ObjIsNode(pNxt)) break;
                            Aig_Obj_t *k0 = Aig_ObjChild0(pNxt), *k1 = Aig_ObjChild1(pNxt);
                            if (Aig_IsComplement(k0) && Aig_ObjIsNode(Aig_Regular(k0))) { pRoot = k0; pRst = k1; }
                            else if (Aig_IsComplement(k1) && Aig_ObjIsNode(Aig_Regular(k1))) { pRoot = k1; pRst = k0; }
                            else break;
                        }
                        if (!Aig_IsComplement(pRoot) || !Aig_ObjIsNode(Aig_Regular(pRoot))) continue;
                        Aig_Obj_t *c0 = Aig_ObjChild0(Aig_Regular(pRoot));
                        Aig_Obj_t *c1 = Aig_ObjChild1(Aig_Regular(pRoot));
                        if (!Aig_IsComplement(c0) || !Aig_ObjIsNode(Aig_Regular(c0))) continue;
                        if (!Aig_IsComplement(c1) || !Aig_ObjIsNode(Aig_Regular(c1))) continue;
                        Aig_Obj_t *a0 = Aig_ObjChild0(Aig_Regular(c0)), *a1 = Aig_ObjChild1(Aig_Regular(c0));
                        Aig_Obj_t *b0 = Aig_ObjChild0(Aig_Regular(c1)), *b1 = Aig_ObjChild1(Aig_Regular(c1));
                        if (a0 == pLo) { Aig_Obj_t *e = Aig_Not(a1); if (b0 == e) { pEn = e; pData = b1; } else if (b1 == e) { pEn = e; pData = b0; } }
                        else if (a1 == pLo) { Aig_Obj_t *e = Aig_Not(a0); if (b0 == e) { pEn = e; pData = b1; } else if (b1 == e) { pEn = e; pData = b0; } }
                        else if (b0 == pLo) { Aig_Obj_t *e = Aig_Not(b1); if (a0 == e) { pEn = e; pData = a1; } else if (a1 == e) { pEn = e; pData = a0; } }
                        else if (b1 == pLo) { Aig_Obj_t *e = Aig_Not(b0); if (a0 == e) { pEn = e; pData = a1; } else if (a1 == e) { pEn = e; pData = a0; } }
                    }
                    if (pEn == NULL) { allOk = 0; break; }
                    if (side == 0)
                    {
                        if (en1 == NULL) { en1 = pEn; rst1 = pRst; }
                        else if (en1 != pEn || rst1 != pRst) { allOk = 0; break; }
                        Vec_PtrPush(vF1, pData);
                    }
                    else
                    {
                        if (en2 == NULL) { en2 = pEn; rst2 = pRst; }
                        else if (en2 != pEn || rst2 != pRst) { allOk = 0; break; }
                        Vec_PtrPush(vF2, pData);
                    }
                }
            }
            if (allOk && nBits >= 2)
            {
                // Separate guards already condition on both enables. Require fixed PIs
                // and mirrored structure there too, and inspect any common reset guard.
                allOk = rst1 == rst2 && Pdr_ManAcccMirror(pAig, vMirror, en1) == en2 &&
                        (rst1 == NULL || Pdr_ManAcccMirror(pAig, vMirror, rst1) == rst1);
                for (int i = 0; i < nBits && allOk; i++)
                {
                    Aig_Obj_t *f1 = (Aig_Obj_t *)Vec_PtrEntry(vF1, i);
                    Aig_Obj_t *f2 = (Aig_Obj_t *)Vec_PtrEntry(vF2, i);
                    allOk = Pdr_ManAcccMirror(pAig, vMirror, f1) == f2 &&
                            Pdr_ManAcccMirror(pAig, vMirror, f2) == f1;
                }
            }
            if (allOk && nBits >= 2)
            {
                // Collect premises only after checking each pair of write cones.
                Vec_Int_t *vL1 = Vec_IntAlloc(64);
                Vec_Ptr_t *vStk = Vec_PtrAlloc(256);
                Aig_ManIncrementTravId(pAig);
                Aig_Obj_t *pCur;
                int fi;
                Vec_PtrForEachEntry(Aig_Obj_t *, vF1, pCur, fi) Vec_PtrPush(vStk, Aig_Regular(pCur));
                while (Vec_PtrSize(vStk) > 0)
                {
                    Aig_Obj_t *u = (Aig_Obj_t *)Vec_PtrPop(vStk);
                    if (Aig_ObjIsTravIdCurrent(pAig, u) || Aig_ObjIsConst1(u)) continue;
                    Aig_ObjSetTravIdCurrent(pAig, u);
                    if (Aig_ObjIsCi(u))
                    {
                        if (Saig_ObjIsLo(pAig, u))
                            Vec_IntPush(vL1, Aig_ObjCioId(u) - nPis);
                    }
                    else if (Aig_ObjIsNode(u))
                    {
                        Vec_PtrPush(vStk, Aig_ObjFanin0(u));
                        Vec_PtrPush(vStk, Aig_ObjFanin1(u));
                    }
                }
                {
                    int mIdx = p->nMuxAcccRules++;
                    Vec_IntWriteEntry(p->vMuxPredToRule, qW, mIdx);
                    Vec_PtrPush(p->vMuxEn1, en1);
                    Vec_PtrPush(p->vMuxEn2, en2);
                    Vec_WecPushLevel(p->vMuxNeqDeps);
                    Vec_WecPushLevel(p->vMux1bA);
                    Vec_WecPushLevel(p->vMux1bB);
                    Vec_Int_t *vNeqD = Vec_WecEntry(p->vMuxNeqDeps, mIdx);
                    Vec_Int_t *v1a = Vec_WecEntry(p->vMux1bA, mIdx);
                    Vec_Int_t *v1b = Vec_WecEntry(p->vMux1bB, mIdx);
                    int li, lid;
                    Vec_IntForEachEntry(vL1, lid, li)
                    {
                        int slid = Vec_IntEntry(p->vSymMap, lid);
                        if (slid == lid) continue;
                        int qp = Vec_IntEntry(p->vEquivMap, lid);
                        int sameIdx = (p->vNeqPartner == NULL || Vec_IntEntry(p->vNeqPartner, lid) == slid);
                        if (qp >= 0 && sameIdx)
                        {
                            if (Vec_IntFind(vNeqD, qp) == -1)
                                Vec_IntPush(vNeqD, qp);
                        }
                        else
                        {
                            int loA = (lid < slid) ? lid : slid;
                            int loB = (lid < slid) ? slid : lid;
                            if (Vec_IntFind(v1a, loA) == -1)
                            {
                                Vec_IntPush(v1a, loA);
                                Vec_IntPush(v1b, loB);
                            }
                        }
                    }
                }
                Vec_IntFree(vL1); Vec_PtrFree(vStk);
            }
            Vec_PtrFree(vF1);
            Vec_PtrFree(vF2);
        }
        Vec_PtrFree(vMirror);
    }
    Vec_IntFree(vSymPi);""",
)

replace_once(
    DEV / "src/proof/pdr/pdrMan.c",
    """    Vec_PtrFreeP(&p->vInfCubes);""",
    """    Vec_IntFreeP(&p->vNzMap);
    Vec_IntFreeP(&p->vNcomplMap);
    Vec_IntFreeP(&p->vNeqPartner);
    Vec_IntFreeP(&p->vNcPartner);
    Vec_IntFreeP(&p->vIsAnyPred);
    Vec_WecFreeP(&p->vNzBits);
    Vec_IntFreeP(&p->vPredSucc);
    Vec_IntFreeP(&p->vPredFail);
    Vec_IntFreeP(&p->vAcccPredToRule);
    Vec_WecFreeP(&p->vAcccNeqDeps);
    Vec_WecFreeP(&p->vAccc1bA);
    Vec_WecFreeP(&p->vAccc1bB);
    Vec_WecFreeP(&p->vAcccWordDone);
    Vec_WecFreeP(&p->vAcccBitDone);
    Vec_IntFreeP(&p->vMuxPredToRule);
    Vec_PtrFreeP(&p->vMuxEn1);
    Vec_PtrFreeP(&p->vMuxEn2);
    Vec_WecFreeP(&p->vMuxNeqDeps);
    Vec_WecFreeP(&p->vMux1bA);
    Vec_WecFreeP(&p->vMux1bB);
    Vec_WecFreeP(&p->vMuxWordDone);
    Vec_WecFreeP(&p->vMuxBitDone);
    Vec_PtrFreeP(&p->vInfCubes);""",
)

replace_once(
    DEV / "src/proof/pdr/pdrMan.c",
    """        Abc_Print(1, "Block =%5d  Oblig =%6d  Clause =%6d  Call =%6d (sat=%.1f%%)  Cex =%4d  Start =%4d  MaxPred =%4d\\n",
                  p->nBlocks, p->nObligs, p->nCubes, p->nCalls, 100.0 * p->nCallsS / p->nCalls, p->nCexesTotal, p->nStarts, p->nMaxPred);""",
    """        Abc_Print(1, "Block =%5d  Oblig =%6d  Clause =%6d  Call =%6d (sat=%.1f%%)  Cex =%4d  Start =%4d  MaxPred =%4d\\n",
                  p->nBlocks, p->nObligs, p->nCubes, p->nCalls, 100.0 * p->nCallsS / p->nCalls, p->nCexesTotal, p->nStarts, p->nMaxPred);
        if (p->pPars->fOrbitInd || p->pPars->fWitnessLift || p->pPars->fCtlLift || p->pPars->fAccc || p->pPars->fWordGfp)
            Abc_Print(1, "SymLift: Orbit=%d Lift=%d/%d(neq=%d,nz=%d,nc=%d) Regen=%d Pruned=%d CTL=%d/%d/%d ACCC=%d(w=%d,mux=%d) WGfp=%d/%d(+%d)\\n",
                      p->nOrbitAdded, p->nLiftSucc, p->nLiftTries,
                      p->nLiftNeq, p->nLiftNz, p->nLiftNcompl,
                      p->nLiftRegenDrops, p->nWitnessPruned,
                      p->nCtlAttempts, p->nCtlBlocked, p->nCtlRescued,
                      p->nAcccClauses, p->nAcccRules, p->nMuxAcccRules,
                      p->nWordGfpSucc, p->nWordGfpCalls, p->nWordGfpClauses);""",
)

# -------------------------------------------------------------------------
# 4. pdrSat.c:
#   (a) Exact 0-inductive semantic clauses for v_neq, v_nz (2-way!), v_ncompl, s_live
#   (b) Pdr_ManEvalLiFromSat
#   (c) OSRI dual-clause (zero-malloc stack path)
# -------------------------------------------------------------------------
replace_once(
    DEV / "src/proof/pdr/pdrSat.c",
    """            SymReg = p->vSymMap->pArray[reg];
            PredicateReg = Vec_IntEntry(p->vEquivMap, reg);""",
    """            SymReg = (p->vNeqPartner != NULL) ? Vec_IntEntry(p->vNeqPartner, reg) : p->vSymMap->pArray[reg];
            PredicateReg = Vec_IntEntry(p->vEquivMap, reg);""",
)

replace_once(
    DEV / "src/proof/pdr/pdrSat.c",
    """            // Add the (!neq_predicate -> equal) constraint
            tempCube->nLits = 3;
            tempCube->nTotal = 3;
            tempCube->Lits[0] = Abc_Var2Lit(reg, 1);
            tempCube->Lits[1] = Abc_Var2Lit(SymReg, 0);
            tempCube->Lits[2] = Abc_Var2Lit(PredicateReg, 1);

            Pdr_ManSolverAddClause(p, k, tempCube);""",
    """            // Add the (!neq_predicate -> equal) constraint
            tempCube->nLits = 3;
            tempCube->nTotal = 3;
            tempCube->Lits[0] = Abc_Var2Lit(reg, 1);
            tempCube->Lits[1] = Abc_Var2Lit(SymReg, 0);
            tempCube->Lits[2] = Abc_Var2Lit(PredicateReg, 1);

            Pdr_ManSolverAddClause(p, k, tempCube);""",
)

# Append NZ, NCOMPL, and s_live 0-inductive semantic clauses right before ABC_FREE(tempCube)
# Let's check exact end of Pdr_ManAddPredicateSemantic:
replace_once(
    DEV / "src/proof/pdr/pdrSat.c",
    """    // Add the constraint for neqinit predicates""",
    """    // SymLift-IC3 v3: exact 0-inductive semantic clauses for v_nz (2-way), v_ncompl, and s_live
    if (p->nNzPredicates > 0 && p->vNzMap != NULL)
    {
        for (reg = 0; reg < p->pAig->nRegs; reg++)
        {
            int nzPred = Vec_IntEntry(p->vNzMap, reg);
            if (nzPred < 0)
                continue;
            // Forward: reg => v_nz  <=>  block cube {reg, ~v_nz}
            tempCube->nLits = 2;
            tempCube->nTotal = 2;
            tempCube->Lits[0] = Abc_Var2Lit(reg, 0);
            tempCube->Lits[1] = Abc_Var2Lit(nzPred, 1);
            Pdr_ManSolverAddClause(p, k, tempCube);
        }
        // Reverse: v_nz => OR_i b_i  <=>  block cube {~b_0, ..., ~b_{w-1}, v_nz}
        if (p->vNzBits != NULL)
        {
            for (reg = 0; reg < p->pAig->nRegs; reg++)
            {
                Vec_Int_t *vBits = Vec_WecEntry(p->vNzBits, reg);
                int w = Vec_IntSize(vBits);
                if (w < 2)
                    continue;
                Pdr_Set_t *pRev = (Pdr_Set_t *)ABC_ALLOC(char, sizeof(Pdr_Set_t) + (w + 1) * sizeof(int));
                pRev->nLits = w + 1;
                pRev->nTotal = w + 1;
                pRev->nRefs = 1;
                pRev->Sign = 0;
                for (int bi = 0; bi < w; bi++)
                    pRev->Lits[bi] = Abc_Var2Lit(Vec_IntEntry(vBits, bi), 1);
                pRev->Lits[w] = Abc_Var2Lit(reg, 0);
                Pdr_ManSolverAddClause(p, k, pRev);
                ABC_FREE(pRev);
            }
        }
    }
    if (p->nNcomplPredicates > 0 && p->vNcomplMap != NULL)
    {
        for (reg = 0; reg < p->pAig->nRegs; reg++)
        {
            int ncPred = Vec_IntEntry(p->vNcomplMap, reg);
            if (ncPred < 0)
                continue;
            SymReg = (p->vNcPartner != NULL) ? Vec_IntEntry(p->vNcPartner, reg) : p->vSymMap->pArray[reg];
            if (SymReg <= reg)
                continue;
            // (1,1): (reg & SymReg) => v_ncompl  <=>  block cube {reg, SymReg, ~v_ncompl}
            tempCube->nLits = 3;
            tempCube->nTotal = 3;
            tempCube->Lits[0] = Abc_Var2Lit(reg, 0);
            tempCube->Lits[1] = Abc_Var2Lit(SymReg, 0);
            tempCube->Lits[2] = Abc_Var2Lit(ncPred, 1);
            Pdr_ManSolverAddClause(p, k, tempCube);
            // (0,0) guarded by s_live: (s_live & ~reg & ~SymReg) => v_ncompl
            if (p->iLiveReg >= 0)
            {
                tempCube->nLits = 4;
                tempCube->nTotal = 4;
                tempCube->Lits[0] = Abc_Var2Lit(reg, 1);
                tempCube->Lits[1] = Abc_Var2Lit(SymReg, 1);
                tempCube->Lits[2] = Abc_Var2Lit(ncPred, 1);
                tempCube->Lits[3] = Abc_Var2Lit(p->iLiveReg, 0);
                Pdr_ManSolverAddClause(p, k, tempCube);
            }
        }
        // 0-inductive liveness implication: reg => s_live  <=>  block cube {reg, ~s_live}
        if (p->iLiveReg >= 0)
        {
            for (reg = 0; reg < p->pAig->nRegs; reg++)
            {
                if (reg == p->iLiveReg)
                    continue;
                tempCube->nLits = 2;
                tempCube->nTotal = 2;
                tempCube->Lits[0] = Abc_Var2Lit(reg, 0);
                tempCube->Lits[1] = Abc_Var2Lit(p->iLiveReg, 1);
                Pdr_ManSolverAddClause(p, k, tempCube);
            }
        }
    }

    // Reset lazy ACCC caches for solver k (crucial on Pdr_ManRestart!)
    if (p->vAcccWordDone != NULL)
    {
        while (Vec_WecSize(p->vAcccWordDone) <= k) Vec_WecPushLevel(p->vAcccWordDone);
        Vec_IntClear(Vec_WecEntry(p->vAcccWordDone, k));
    }
    if (p->vAcccBitDone != NULL)
    {
        while (Vec_WecSize(p->vAcccBitDone) <= k) Vec_WecPushLevel(p->vAcccBitDone);
        Vec_IntClear(Vec_WecEntry(p->vAcccBitDone, k));
    }
    if (p->vMuxWordDone != NULL)
    {
        while (Vec_WecSize(p->vMuxWordDone) <= k) Vec_WecPushLevel(p->vMuxWordDone);
        Vec_IntClear(Vec_WecEntry(p->vMuxWordDone, k));
    }
    if (p->vMuxBitDone != NULL)
    {
        while (Vec_WecSize(p->vMuxBitDone) <= k) Vec_WecPushLevel(p->vMuxBitDone);
        Vec_IntClear(Vec_WecEntry(p->vMuxBitDone, k));
    }

    // Add the constraint for neqinit predicates""",
)

eval_li_code = r"""
static int Pdr_ManSatVarLookup(Pdr_Man_t *p, int k, Aig_Obj_t *pObj)
{
    int iObj = Aig_ObjId(pObj);
    if (p->pPars->fMonoCnf)
        return p->pCnf1->pVarNums[iObj];
    if (p->pvId2Vars == NULL)
        return -1;
    Vec_Int_t *vMap = p->pvId2Vars + iObj;
    if (k >= Vec_IntSize(vMap))
        return -1;
    return Vec_IntEntry(vMap, k);
}

int Pdr_ManEvalLiFromSat(Pdr_Man_t *p, int k, int regId)
{
    sat_solver *pSat = Pdr_ManSolver(p, k);
    Aig_Obj_t *pLi = Saig_ManLi(p->pAig, regId);
    Aig_Obj_t *pDriver = Aig_ObjFanin0(pLi);
    int fCompl = Aig_ObjFaninC0(pLi);
    int iVar = Pdr_ManSatVarLookup(p, k, pDriver);
    if (Aig_ObjIsConst1(pDriver))
        return 1 ^ fCompl;
    if ((p->pPars->fMonoCnf ? (iVar >= 0) : (iVar > 0)) && iVar < sat_solver_nvars(pSat))
        return (sat_solver_var_value(pSat, iVar) & 1) ^ fCompl;
    return -1; // unencoded driver, no model value
}

// Safe SAT literal materializer for any internal AIG node (cut-root OR non-cut-root!)
static int Pdr_ManNodeSatLit(Pdr_Man_t *p, int k, Aig_Obj_t *pNode)
{
    int fCompl = Aig_IsComplement(pNode);
    Aig_Obj_t *pReg = Aig_Regular(pNode);
    int iObj = Aig_ObjId(pReg);
    sat_solver *pSat = Pdr_ManSolver(p, k);

    if (Aig_ObjIsConst1(pReg))
    {
        int iVar = Pdr_ObjSatVar(p, k, 3, pReg);
        return Abc_Var2Lit(iVar, fCompl);
    }
    if (p->pPars->fMonoCnf || Aig_ObjIsCi(pReg) || Aig_ObjIsCo(pReg) ||
        (p->pCnf2 != NULL && p->pCnf2->pObj2Count[iObj] > 0))
    {
        int iVar = Pdr_ObjSatVar(p, k, 3, pReg);
        return Abc_Var2Lit(iVar, fCompl);
    }
    // Non-cut-root internal AND gate: memoize in pvId2Vars[iObj][k] and emit exact 3-clause Tseitin AND
    Vec_Int_t *vId2Vars = p->pvId2Vars + iObj;
    if (Vec_IntSize(vId2Vars) == 0)
        Vec_IntGrow(vId2Vars, 2 * k + 1);
    int iVar = Vec_IntGetEntry(vId2Vars, k);
    if (iVar == 0)
    {
        int l0 = Pdr_ManNodeSatLit(p, k, Aig_ObjChild0(pReg));
        int l1 = Pdr_ManNodeSatLit(p, k, Aig_ObjChild1(pReg));
        Vec_Int_t *vVar2Ids = (Vec_Int_t *)Vec_PtrEntry(&p->vVar2Ids, k);
        iVar = Vec_IntSize(vVar2Ids);
        Vec_IntPush(vVar2Ids, iObj);
        Vec_IntWriteEntry(vId2Vars, k, iVar);
        sat_solver_setnvars(pSat, iVar + 1);
        int lOut = Abc_Var2Lit(iVar, 0);
        int c2[2], c3[3];
        c2[0] = Abc_LitNot(lOut); c2[1] = l0; sat_solver_addclause(pSat, c2, c2 + 2);
        c2[0] = Abc_LitNot(lOut); c2[1] = l1; sat_solver_addclause(pSat, c2, c2 + 2);
        c3[0] = lOut; c3[1] = Abc_LitNot(l0); c3[2] = Abc_LitNot(l1); sat_solver_addclause(pSat, c3, c3 + 3);
    }
    return Abc_Var2Lit(iVar, fCompl);
}

// SymLift-IC3 M4 (-A): Lazy Automorphic Transition Congruence Closure (ACCC + Mux-ACCC)
// Does NOT touch p->vLits!
void Pdr_ManEnsureAcccForCube(Pdr_Man_t *p, int k, Pdr_Set_t *pCube)
{
    sat_solver *pSat;
    Vec_Int_t *vWordDone, *vBitDone;
    int i, j, addedAny = 0;

    if (!p->pPars->fAccc || p->nAcccRules <= 0 || p->vAcccPredToRule == NULL || pCube == NULL)
        return;
    pSat = Pdr_ManSolver(p, k);
    if (pSat == NULL)
        return;

    while (Vec_WecSize(p->vAcccWordDone) <= k) Vec_WecPushLevel(p->vAcccWordDone);
    while (Vec_WecSize(p->vAcccBitDone) <= k) Vec_WecPushLevel(p->vAcccBitDone);
    while (Vec_WecSize(p->vMuxWordDone) <= k) Vec_WecPushLevel(p->vMuxWordDone);
    while (Vec_WecSize(p->vMuxBitDone) <= k) Vec_WecPushLevel(p->vMuxBitDone);
    vWordDone = Vec_WecEntry(p->vAcccWordDone, k);
    vBitDone = Vec_WecEntry(p->vAcccBitDone, k);
    Vec_Int_t *vMuxWDone = Vec_WecEntry(p->vMuxWordDone, k);
    Vec_Int_t *vMuxBDone = Vec_WecEntry(p->vMuxBitDone, k);

    for (i = 0; i < pCube->nLits; i++)
    {
        int lit = pCube->Lits[i];
        int reg, rIdx, mIdx, predNeq, symReg;
        if (lit == -1) continue;
        reg = Abc_Lit2Var(lit);

        // Case A: positive word-level v_neq(w)' in pCube
        rIdx = Vec_IntEntry(p->vAcccPredToRule, reg);
        mIdx = (p->vMuxPredToRule != NULL) ? Vec_IntEntry(p->vMuxPredToRule, reg) : -1;
        if (mIdx >= 0 && !Abc_LitIsCompl(lit) && Vec_IntFind(vMuxWDone, mIdx) == -1)
        {
            // Mux-ACCC Write-Enable + Hold split congruence!
            Aig_Obj_t *en1 = (Aig_Obj_t *)Vec_PtrEntry(p->vMuxEn1, mIdx);
            Aig_Obj_t *en2 = (Aig_Obj_t *)Vec_PtrEntry(p->vMuxEn2, mIdx);
            int lEn1 = Pdr_ManNodeSatLit(p, k, en1);
            int lEn2 = Pdr_ManNodeSatLit(p, k, en2);
            int vLi = Pdr_ObjSatVar(p, k, 2, Saig_ManLi(p->pAig, reg));
            int vLoSelf = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, reg));
            Vec_Int_t *vNeqs = Vec_WecEntry(p->vMuxNeqDeps, mIdx);
            Vec_Int_t *v1a = Vec_WecEntry(p->vMux1bA, mIdx);
            Vec_Int_t *v1b = Vec_WecEntry(p->vMux1bB, mIdx);
            // Never silently truncate dependencies (soundness invariant!)
            if (Vec_IntSize(vNeqs) + Vec_IntSize(v1a) > 110)
                { Vec_IntPush(vMuxWDone, mIdx); goto after_mux_w; }
            int clBuf[128];
            int nCl = 0, RetValue;
            // 1. Write-Enable Congruence: (~en1 | ~en2 | dep_neq(f) | dep_1b(f) | ~v_neq(w)')
            clBuf[nCl++] = Abc_LitNot(lEn1);
            clBuf[nCl++] = Abc_LitNot(lEn2);
            for (j = 0; j < Vec_IntSize(vNeqs); j++)
            {
                int vLo = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, Vec_IntEntry(vNeqs, j)));
                clBuf[nCl++] = Abc_Var2Lit(vLo, 0);
            }
            for (j = 0; j < Vec_IntSize(v1a); j++)
            {
                int vA = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, Vec_IntEntry(v1a, j)));
                int vB = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, Vec_IntEntry(v1b, j)));
                int dLit = Abc_Var2Lit(Pdr_ManFreeVar(p, k), 0);
                int tBuf[3];
                tBuf[0] = Abc_Var2Lit(vA, 1); tBuf[1] = Abc_Var2Lit(vB, 0); tBuf[2] = dLit;
                sat_solver_addclause(pSat, tBuf, tBuf + 3);
                tBuf[0] = Abc_Var2Lit(vA, 0); tBuf[1] = Abc_Var2Lit(vB, 1); tBuf[2] = dLit;
                sat_solver_addclause(pSat, tBuf, tBuf + 3);
                tBuf[0] = Abc_Var2Lit(vA, 0); tBuf[1] = Abc_Var2Lit(vB, 0); tBuf[2] = Abc_LitNot(dLit);
                sat_solver_addclause(pSat, tBuf, tBuf + 3);
                tBuf[0] = Abc_Var2Lit(vA, 1); tBuf[1] = Abc_Var2Lit(vB, 1); tBuf[2] = Abc_LitNot(dLit);
                sat_solver_addclause(pSat, tBuf, tBuf + 3);
                clBuf[nCl++] = dLit;
            }
            clBuf[nCl++] = Abc_Var2Lit(vLi, 1);
            RetValue = sat_solver_addclause(pSat, clBuf, clBuf + nCl);
            assert(RetValue == 1);
            // 2. Hold Congruence: (en1 | en2 | v_neq(w) | ~v_neq(w)')
            clBuf[0] = lEn1; clBuf[1] = lEn2; clBuf[2] = Abc_Var2Lit(vLoSelf, 0); clBuf[3] = Abc_Var2Lit(vLi, 1);
            RetValue = sat_solver_addclause(pSat, clBuf, clBuf + 4);
            assert(RetValue == 1);
            Vec_IntPush(vMuxWDone, mIdx);
            p->nAcccClauses += 2;
            addedAny = 1;
        }
        after_mux_w:
        if (rIdx >= 0 && !Abc_LitIsCompl(lit))
        {
            if (Vec_IntFind(vWordDone, rIdx) == -1)
            {
                Vec_Int_t *vNeqs = Vec_WecEntry(p->vAcccNeqDeps, rIdx);
                Vec_Int_t *v1a = Vec_WecEntry(p->vAccc1bA, rIdx);
                Vec_Int_t *v1b = Vec_WecEntry(p->vAccc1bB, rIdx);
                if (Vec_IntSize(vNeqs) + Vec_IntSize(v1a) > 110)
                    { Vec_IntPush(vWordDone, rIdx); continue; }
                int clBuf[128];
                int nCl = 0, RetValue;
                int vLi = Pdr_ObjSatVar(p, k, 2, Saig_ManLi(p->pAig, reg));
                for (j = 0; j < Vec_IntSize(vNeqs); j++)
                {
                    int qDep = Vec_IntEntry(vNeqs, j);
                    int vLo = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, qDep));
                    clBuf[nCl++] = Abc_Var2Lit(vLo, 0);
                }
                for (j = 0; j < Vec_IntSize(v1a); j++)
                {
                    int a = Vec_IntEntry(v1a, j), b = Vec_IntEntry(v1b, j);
                    int vA = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, a));
                    int vB = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, b));
                    int dVar = Pdr_ManFreeVar(p, k);
                    int dLit = Abc_Var2Lit(dVar, 0);
                    int tBuf[3];
                    tBuf[0] = Abc_Var2Lit(vA, 1); tBuf[1] = Abc_Var2Lit(vB, 0); tBuf[2] = dLit;
                    sat_solver_addclause(pSat, tBuf, tBuf + 3);
                    tBuf[0] = Abc_Var2Lit(vA, 0); tBuf[1] = Abc_Var2Lit(vB, 1); tBuf[2] = dLit;
                    sat_solver_addclause(pSat, tBuf, tBuf + 3);
                    tBuf[0] = Abc_Var2Lit(vA, 0); tBuf[1] = Abc_Var2Lit(vB, 0); tBuf[2] = Abc_LitNot(dLit);
                    sat_solver_addclause(pSat, tBuf, tBuf + 3);
                    tBuf[0] = Abc_Var2Lit(vA, 1); tBuf[1] = Abc_Var2Lit(vB, 1); tBuf[2] = Abc_LitNot(dLit);
                    sat_solver_addclause(pSat, tBuf, tBuf + 3);
                    clBuf[nCl++] = dLit;
                }
                clBuf[nCl++] = Abc_Var2Lit(vLi, 1);
                RetValue = sat_solver_addclause(pSat, clBuf, clBuf + nCl);
                assert(RetValue == 1);
                Vec_IntPush(vWordDone, rIdx);
                p->nAcccClauses++;
                addedAny = 1;
            }
            continue;
        }

        // Case B: bit-level opposite symmetric pair (r, ~sym(r)) in an ACCC word
        if (p->vEquivMap != NULL && p->vSymMap != NULL)
        {
            predNeq = Vec_IntEntry(p->vEquivMap, reg);
            if (predNeq >= 0 && Vec_IntEntry(p->vAcccPredToRule, predNeq) >= 0)
            {
                symReg = Vec_IntEntry(p->vSymMap, reg);
                if (symReg > reg)
                {
                    int oppLit = Abc_Var2Lit(symReg, !Abc_LitIsCompl(lit));
                    int hasOpp = 0;
                    for (j = 0; j < pCube->nLits; j++)
                        if (pCube->Lits[j] == oppLit) { hasOpp = 1; break; }
                    if (hasOpp && Vec_IntFind(vBitDone, reg) == -1)
                    {
                        mIdx = (p->vMuxPredToRule != NULL) ? Vec_IntEntry(p->vMuxPredToRule, predNeq) : -1;
                        if (mIdx >= 0 && Vec_IntFind(vMuxBDone, reg) == -1)
                        {
                            Aig_Obj_t *en1 = (Aig_Obj_t *)Vec_PtrEntry(p->vMuxEn1, mIdx);
                            Aig_Obj_t *en2 = (Aig_Obj_t *)Vec_PtrEntry(p->vMuxEn2, mIdx);
                            int lEn1 = Pdr_ManNodeSatLit(p, k, en1);
                            int lEn2 = Pdr_ManNodeSatLit(p, k, en2);
                            int vLi1 = Pdr_ObjSatVar(p, k, 3, Saig_ManLi(p->pAig, reg));
                            int vLi2 = Pdr_ObjSatVar(p, k, 3, Saig_ManLi(p->pAig, symReg));
                            int vLo1 = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, reg));
                            int vLo2 = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, symReg));
                            Vec_Int_t *vNeqs = Vec_WecEntry(p->vMuxNeqDeps, mIdx);
                            Vec_Int_t *v1a = Vec_WecEntry(p->vMux1bA, mIdx);
                            Vec_Int_t *v1b = Vec_WecEntry(p->vMux1bB, mIdx);
                            if (Vec_IntSize(vNeqs) + Vec_IntSize(v1a) > 110)
                                { Vec_IntPush(vMuxBDone, reg); goto after_mux_b; }
                            int clBuf[128];
                            int nBase = 0, RetValue;
                            clBuf[nBase++] = Abc_LitNot(lEn1);
                            clBuf[nBase++] = Abc_LitNot(lEn2);
                            for (j = 0; j < Vec_IntSize(vNeqs); j++)
                            {
                                int vLo = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, Vec_IntEntry(vNeqs, j)));
                                clBuf[nBase++] = Abc_Var2Lit(vLo, 0);
                            }
                            for (j = 0; j < Vec_IntSize(v1a); j++)
                            {
                                int vA = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, Vec_IntEntry(v1a, j)));
                                int vB = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, Vec_IntEntry(v1b, j)));
                                int dLit = Abc_Var2Lit(Pdr_ManFreeVar(p, k), 0);
                                int tBuf[3];
                                tBuf[0] = Abc_Var2Lit(vA, 1); tBuf[1] = Abc_Var2Lit(vB, 0); tBuf[2] = dLit;
                                sat_solver_addclause(pSat, tBuf, tBuf + 3);
                                tBuf[0] = Abc_Var2Lit(vA, 0); tBuf[1] = Abc_Var2Lit(vB, 1); tBuf[2] = dLit;
                                sat_solver_addclause(pSat, tBuf, tBuf + 3);
                                tBuf[0] = Abc_Var2Lit(vA, 0); tBuf[1] = Abc_Var2Lit(vB, 0); tBuf[2] = Abc_LitNot(dLit);
                                sat_solver_addclause(pSat, tBuf, tBuf + 3);
                                tBuf[0] = Abc_Var2Lit(vA, 1); tBuf[1] = Abc_Var2Lit(vB, 1); tBuf[2] = Abc_LitNot(dLit);
                                sat_solver_addclause(pSat, tBuf, tBuf + 3);
                                clBuf[nBase++] = dLit;
                            }
                            clBuf[nBase] = Abc_Var2Lit(vLi1, 1); clBuf[nBase + 1] = Abc_Var2Lit(vLi2, 0);
                            RetValue = sat_solver_addclause(pSat, clBuf, clBuf + nBase + 2); assert(RetValue == 1);
                            clBuf[nBase] = Abc_Var2Lit(vLi1, 0); clBuf[nBase + 1] = Abc_Var2Lit(vLi2, 1);
                            RetValue = sat_solver_addclause(pSat, clBuf, clBuf + nBase + 2); assert(RetValue == 1);
                            // NOTE: bit-level hold congruence is implied by Tr via unit propagation; intentionally omitted.
                            (void)vLo1; (void)vLo2;
                            Vec_IntPush(vMuxBDone, reg);
                            p->nAcccClauses += 2;
                            addedAny = 1;
                        }
                        after_mux_b:
                        rIdx = Vec_IntEntry(p->vAcccPredToRule, predNeq);
                        Vec_Int_t *vNeqs = Vec_WecEntry(p->vAcccNeqDeps, rIdx);
                        Vec_Int_t *v1a = Vec_WecEntry(p->vAccc1bA, rIdx);
                        Vec_Int_t *v1b = Vec_WecEntry(p->vAccc1bB, rIdx);
                        if (Vec_IntSize(vNeqs) + Vec_IntSize(v1a) > 110)
                            { Vec_IntPush(vBitDone, reg); continue; }
                        int clBuf[128];
                        int nBase = 0, RetValue;
                        int vLi1 = Pdr_ObjSatVar(p, k, 3, Saig_ManLi(p->pAig, reg));
                        int vLi2 = Pdr_ObjSatVar(p, k, 3, Saig_ManLi(p->pAig, symReg));
                        for (j = 0; j < Vec_IntSize(vNeqs); j++)
                        {
                            int qDep = Vec_IntEntry(vNeqs, j);
                            int vLo = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, qDep));
                            clBuf[nBase++] = Abc_Var2Lit(vLo, 0);
                        }
                        for (j = 0; j < Vec_IntSize(v1a); j++)
                        {
                            int a = Vec_IntEntry(v1a, j), b = Vec_IntEntry(v1b, j);
                            int vA = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, a));
                            int vB = Pdr_ObjSatVar(p, k, 3, Saig_ManLo(p->pAig, b));
                            int dVar = Pdr_ManFreeVar(p, k);
                            int dLit = Abc_Var2Lit(dVar, 0);
                            int tBuf[3];
                            tBuf[0] = Abc_Var2Lit(vA, 1); tBuf[1] = Abc_Var2Lit(vB, 0); tBuf[2] = dLit;
                            sat_solver_addclause(pSat, tBuf, tBuf + 3);
                            tBuf[0] = Abc_Var2Lit(vA, 0); tBuf[1] = Abc_Var2Lit(vB, 1); tBuf[2] = dLit;
                            sat_solver_addclause(pSat, tBuf, tBuf + 3);
                            tBuf[0] = Abc_Var2Lit(vA, 0); tBuf[1] = Abc_Var2Lit(vB, 0); tBuf[2] = Abc_LitNot(dLit);
                            sat_solver_addclause(pSat, tBuf, tBuf + 3);
                            tBuf[0] = Abc_Var2Lit(vA, 1); tBuf[1] = Abc_Var2Lit(vB, 1); tBuf[2] = Abc_LitNot(dLit);
                            sat_solver_addclause(pSat, tBuf, tBuf + 3);
                            clBuf[nBase++] = dLit;
                        }
                        clBuf[nBase]     = Abc_Var2Lit(vLi1, 1);
                        clBuf[nBase + 1] = Abc_Var2Lit(vLi2, 0);
                        RetValue = sat_solver_addclause(pSat, clBuf, clBuf + nBase + 2);
                        assert(RetValue == 1);
                        clBuf[nBase]     = Abc_Var2Lit(vLi1, 0);
                        clBuf[nBase + 1] = Abc_Var2Lit(vLi2, 1);
                        RetValue = sat_solver_addclause(pSat, clBuf, clBuf + nBase + 2);
                        assert(RetValue == 1);
                        Vec_IntPush(vBitDone, reg);
                        p->nAcccClauses += 2;
                        addedAny = 1;
                    }
                }
            }
        }
    }
    if (addedAny)
        sat_solver_compress(pSat);
}
"""

replace_once(
    DEV / "src/proof/pdr/pdrSat.c",
    """void Pdr_ManCollectValues(Pdr_Man_t *p, int k, Vec_Int_t *vObjIds, Vec_Int_t *vValues)""",
    eval_li_code + "\nvoid Pdr_ManCollectValues(Pdr_Man_t *p, int k, Vec_Int_t *vObjIds, Vec_Int_t *vValues)",
)

replace_once(
    DEV / "src/proof/pdr/pdrSat.c",
    """        if (fUseLit)
        {
            fLitUsed = 1;
            Vec_IntAddToEntry(p->vActVars, k, 1);
            // add the cube in terms of current state variables
            vLits = Pdr_ManCubeToLits(p, k, pCube, 1, 0);

            // add activation literal
            Lit = Abc_Var2Lit(Pdr_ManFreeVar(p, k), 0);
            // Abc_Print(1, "Original activation literal: %d\\n", Lit);
            // add activation literal
            Vec_IntPush(vLits, Lit);
            RetValue = sat_solver_addclause(pSat, Vec_IntArray(vLits), Vec_IntArray(vLits) + Vec_IntSize(vLits));
            assert(RetValue == 1);""",
    """        if (fUseLit)
        {
            int symLitsBuf[256];
            int nSymLits = 0;
            fLitUsed = 1;
            Vec_IntAddToEntry(p->vActVars, k, 1);

            // SymLift-IC3 M1 (OSRI): zero-malloc stack path for (~sigma(c)(x) | act)
            if (p->pPars->fOrbitInd && p->pPars->fUseSymmetry && p->pPars->pRelFileName != NULL && p->vSymMap != NULL && pCube->nLits <= 255)
            {
                int _oi, _hasPos = 0, _isDiff = 0;
                for (_oi = 0; _oi < pCube->nLits; _oi++)
                {
                    int _l = pCube->Lits[_oi];
                    if (_l == -1) continue;
                    if (!Abc_LitIsCompl(_l)) _hasPos = 1;
                    if (Vec_IntEntry(p->vSymMap, Abc_Lit2Var(_l)) != Abc_Lit2Var(_l)) _isDiff = 1;
                }
                if (_hasPos && _isDiff)
                {
                    for (_oi = 0; _oi < pCube->nLits; _oi++)
                    {
                        int _l = pCube->Lits[_oi];
                        if (_l == -1) continue;
                        int _sreg = Vec_IntEntry(p->vSymMap, Abc_Lit2Var(_l));
                        Aig_Obj_t *_pLo = Saig_ManLo(p->pAig, _sreg);
                        int _svar = Pdr_ObjSatVar(p, k, 3, _pLo);
                        symLitsBuf[nSymLits++] = Abc_Var2Lit(_svar, 1 ^ Abc_LitIsCompl(_l));
                    }
                }
            }

            // add the cube in terms of current state variables
            vLits = Pdr_ManCubeToLits(p, k, pCube, 1, 0);

            // add activation literal
            Lit = Abc_Var2Lit(Pdr_ManFreeVar(p, k), 0);
            // add (~c(x) | act)
            Vec_IntPush(vLits, Lit);
            RetValue = sat_solver_addclause(pSat, Vec_IntArray(vLits), Vec_IntArray(vLits) + Vec_IntSize(vLits));
            assert(RetValue == 1);

            // add (~sigma(c)(x) | act) sharing the exact same activation literal
            if (nSymLits > 0)
            {
                symLitsBuf[nSymLits++] = Lit;
                RetValue = sat_solver_addclause(pSat, symLitsBuf, symLitsBuf + nSymLits);
                assert(RetValue == 1);
                p->nOrbitAdded++;
            }""",
)

replace_once(
    DEV / "src/proof/pdr/pdrSat.c",
    """        // solve
        clk = Abc_Clock();""",
    """        // SymLift-IC3 M4 (-G): Lazily assert Automorphic Transition Congruence clauses for pCube
        if (p->pPars->fAccc && p->nAcccRules > 0)
            Pdr_ManEnsureAcccForCube(p, k, pCube);

        // solve
        clk = Abc_Clock();""",
)

# -------------------------------------------------------------------------
# 5. pdrCore.c: Unified Multi-Relational CP-Lift (-W) + CTL-Lift (-K)
# -------------------------------------------------------------------------
replace_once(
    DEV / "src/proof/pdr/pdrCore.c",
    """    pPars->fExhaustivePredicate = 0;
    pPars->pInvFileName = NULL; // invariant file name""",
    """    pPars->fExhaustivePredicate = 0;
    pPars->fOrbitInd = 0;
    pPars->fWitnessLift = 0;
    pPars->fCtlLift = 0;
    pPars->fAccc = 0;
    pPars->fWordGfp = 0;
    pPars->pInvFileName = NULL; // invariant file name""",
)

symlift_v3_core = r"""
#define SYMLIFT_MAX_GROUPS 64
#define SYMLIFT_MAX_GROUP_LITS 64
#define SYMLIFT_MAX_CTL_DEPTH 2
#define SYMLIFT_MAX_CTL_TRIES_MASK 3
#define SYMLIFT_MAX_CTL_TRIES_TOTAL 6

extern int Pdr_ManGeneralize(Pdr_Man_t *p, int k, Pdr_Set_t *pCube, Pdr_Set_t **ppPred, Pdr_Set_t **ppCubeMin);

static Pdr_Set_t *Pdr_ManBuildLiftedCube(
    Pdr_Set_t *pCube,
    int nGroups,
    int predIds[],
    int groupSizes[],
    int groupLits[][SYMLIFT_MAX_GROUP_LITS],
    uint64_t mask)
{
    int i, g, m, drop;
    int maxLits = pCube->nLits + nGroups;
    Pdr_Set_t *pCand = (Pdr_Set_t *)ABC_ALLOC(char, sizeof(Pdr_Set_t) + maxLits * sizeof(int));
    pCand->nLits = 0;
    pCand->nTotal = 0;
    pCand->nRefs = 1;
    pCand->Sign = 0;

    for (i = 0; i < pCube->nLits; i++)
    {
        int lit = pCube->Lits[i];
        if (lit == -1) continue;
        drop = 0;
        for (g = 0; g < nGroups && !drop; g++)
        {
            if (!((mask >> g) & 1ULL)) continue;
            for (m = 0; m < groupSizes[g]; m++)
                if (groupLits[g][m] == lit) { drop = 1; break; }
        }
        if (!drop)
        {
            pCand->Lits[pCand->nLits++] = lit;
            pCand->Sign |= ((word)1) << (lit % 63);
        }
    }
    for (g = 0; g < nGroups; g++)
    {
        if ((mask >> g) & 1ULL)
        {
            int plit = Abc_Var2Lit(predIds[g], 0);
            int dup = 0;
            for (i = 0; i < pCand->nLits; i++)
                if (pCand->Lits[i] == plit) { dup = 1; break; }
            if (!dup)
            {
                pCand->Lits[pCand->nLits++] = plit;
                pCand->Sign |= ((word)1) << (plit % 63);
            }
        }
    }
    pCand->nTotal = pCand->nLits;
    Vec_IntSelectSort(pCand->Lits, pCand->nLits);
    return pCand;
}

static void Pdr_ManAddSoundLemmaAt(Pdr_Man_t *p, int kStart, Pdr_Set_t *pLemma)
{
    int kMax = Vec_PtrSize(p->vSolvers) - 1;
    int kF, i, RetValue;
    for (kF = kStart; kF < kMax; kF++)
    {
        RetValue = Pdr_ManCheckCube(p, kF, pLemma, NULL, 0, 0, 1);
        if (RetValue != 1)
            break;
    }
    for (i = 0; i < pLemma->nLits; i++)
    {
        int reg = Abc_Lit2Var(pLemma->Lits[i]);
        if ((Vec_IntEntry(p->vPrio, reg) >> p->nPrioShift) == 0)
            p->nAbsFlops++;
        Vec_IntAddToEntry(p->vPrio, reg, 1 << p->nPrioShift);
    }
    Vec_VecPush(p->vClauses, kF, pLemma); // consumes ref
    p->rescueEpoch++;
    p->nCubes++;
    for (i = 1; i <= kF; i++)
        Pdr_ManSolverAddClause(p, i, pLemma);
}

static int Pdr_ManAddLiftGroupLit(
    int *pnGroups,
    int predIds[],
    int groupKinds[],
    int groupSizes[],
    int groupLits[][SYMLIFT_MAX_GROUP_LITS],
    int predId,
    int kind,
    int lit)
{
    int g, gIdx = -1;
    for (g = 0; g < *pnGroups; g++)
        if (predIds[g] == predId) { gIdx = g; break; }
    if (gIdx == -1)
    {
        if (*pnGroups >= SYMLIFT_MAX_GROUPS) return -1;
        gIdx = (*pnGroups)++;
        predIds[gIdx] = predId;
        groupKinds[gIdx] = kind;
        groupSizes[gIdx] = 0;
    }
    for (int m = 0; m < groupSizes[gIdx]; m++)
        if (groupLits[gIdx][m] == lit) return gIdx;
    if (groupSizes[gIdx] < SYMLIFT_MAX_GROUP_LITS)
        groupLits[gIdx][groupSizes[gIdx]++] = lit;
    return gIdx;
}

static int Pdr_ManWitnessPredicateLift(Pdr_Man_t *p, int k, Pdr_Set_t *pCubeMin, Pdr_Set_t **ppOutCube)
{
    int predIds[SYMLIFT_MAX_GROUPS];
    int groupKinds[SYMLIFT_MAX_GROUPS]; // 1=neq, 2=ncompl, 3=nz
    int groupSizes[SYMLIFT_MAX_GROUPS];
    int groupLits[SYMLIFT_MAX_GROUPS][SYMLIFT_MAX_GROUP_LITS];
    int used[512];
    int nGroups = 0;
    int i, j, g, m, RetValue;
    uint64_t mask;
    int ctlTriesMask = 0;
    int ctlTriesTotal = 0;
    int liftStep = 0;
    int rescuedThisCall = 0;

    *ppOutCube = NULL;
    if (p->vSymMap == NULL || pCubeMin == NULL || pCubeMin->nLits <= 0 || pCubeMin->nLits > 512)
        return 0;
    if (p->nPredicates <= 0 && p->nNzPredicates <= 0 && p->nNcomplPredicates <= 0)
        return 0;

    for (i = 0; i < pCubeMin->nLits; i++) used[i] = 0;

    // Pass 1: Opposite-polarity symmetric pairs -> Type 1 (v_neq)
    if (p->nPredicates > 0 && p->vEquivMap != NULL)
    {
        for (i = 0; i < pCubeMin->nLits; i++)
        {
            if (used[i]) continue;
            int lit = pCubeMin->Lits[i];
            if (lit == -1) continue;
            int var = Abc_Lit2Var(lit);
            int predId = Vec_IntEntry(p->vEquivMap, var);
            if (predId < 0) continue;
            int symVar = (p->vNeqPartner != NULL) ? Vec_IntEntry(p->vNeqPartner, var) : Vec_IntEntry(p->vSymMap, var);
            if (symVar < 0 || symVar == var) continue;
            int symLit = Abc_Var2Lit(symVar, !Abc_LitIsCompl(lit));
            int symIdx = -1, alreadyHasPred = 0;
            for (j = 0; j < pCubeMin->nLits; j++)
            {
                if (pCubeMin->Lits[j] == symLit && !used[j]) symIdx = j;
                if (pCubeMin->Lits[j] == Abc_Var2Lit(predId, 0)) alreadyHasPred = 1;
            }
            if (symIdx < 0 || alreadyHasPred) continue;
            Pdr_ManAddLiftGroupLit(&nGroups, predIds, groupKinds, groupSizes, groupLits, predId, 1, lit);
            Pdr_ManAddLiftGroupLit(&nGroups, predIds, groupKinds, groupSizes, groupLits, predId, 1, symLit);
            used[i] = 1;
            used[symIdx] = 1;
        }
    }

    // Pass 2: Same-polarity symmetric pairs -> Type 2 (v_ncompl)
    if (p->nNcomplPredicates > 0 && p->vNcomplMap != NULL)
    {
        for (i = 0; i < pCubeMin->nLits; i++)
        {
            if (used[i]) continue;
            int lit = pCubeMin->Lits[i];
            if (lit == -1) continue;
            int var = Abc_Lit2Var(lit);
            int predId = Vec_IntEntry(p->vNcomplMap, var);
            if (predId < 0) continue;
            // Only skip v_ncompl on (1,1) if v_neq already proved this word is equal (not complemented)!
            if (!Abc_LitIsCompl(lit) && p->vEquivMap != NULL)
            {
                int eqP = Vec_IntEntry(p->vEquivMap, var);
                if (eqP >= 0 && Vec_IntEntry(p->vPredSucc, eqP) > 0 && Vec_IntEntry(p->vPredSucc, predId) == 0)
                    continue;
            }
            int symVar = (p->vNcPartner != NULL) ? Vec_IntEntry(p->vNcPartner, var) : Vec_IntEntry(p->vSymMap, var);
            if (symVar < 0 || symVar == var) continue;
            int symLit = Abc_Var2Lit(symVar, Abc_LitIsCompl(lit));
            int symIdx = -1, alreadyHasPred = 0, otherPos = 0;
            for (j = 0; j < pCubeMin->nLits; j++)
            {
                if (j != i && pCubeMin->Lits[j] == symLit && !used[j]) symIdx = j;
                if (pCubeMin->Lits[j] == Abc_Var2Lit(predId, 0)) alreadyHasPred = 1;
            }
            if (symIdx < 0 || alreadyHasPred) continue;
            // For (0,0) pair, verify another positive literal exists so cube implies s_live=1
            if (Abc_LitIsCompl(lit))
            {
                if (p->iLiveReg < 0) continue;
                for (j = 0; j < pCubeMin->nLits; j++)
                    if (j != i && j != symIdx && pCubeMin->Lits[j] != -1 && !Abc_LitIsCompl(pCubeMin->Lits[j]))
                        { otherPos = 1; break; }
                if (!otherPos) continue;
            }
            Pdr_ManAddLiftGroupLit(&nGroups, predIds, groupKinds, groupSizes, groupLits, predId, 2, lit);
            Pdr_ManAddLiftGroupLit(&nGroups, predIds, groupKinds, groupSizes, groupLits, predId, 2, symLit);
            used[i] = 1;
            used[symIdx] = 1;
        }
    }

    // Pass 3: Conditional Guard Lifting — unpaired positive bits -> Type 3 (v_nz)
    // Lift v_nz ONLY when the cube also involves a relational predicate/group (NEQ or NCOMPL),
    // avoiding wasted speculative NZ lifting on single-copy reachability cubes (e.g., Cache)!
    if (p->nNzPredicates > 0 && p->vNzMap != NULL)
    {
        int hasRelContext = (nGroups > 0);
        if (!hasRelContext && p->vIsAnyPred != NULL)
        {
            for (i = 0; i < pCubeMin->nLits; i++)
            {
                int lit = pCubeMin->Lits[i];
                if (lit == -1) continue;
                int kind = Vec_IntEntry(p->vIsAnyPred, Abc_Lit2Var(lit));
                if (kind == 1 || kind == 3) { hasRelContext = 1; break; }
            }
        }
        if (hasRelContext)
        for (i = 0; i < pCubeMin->nLits; i++)
        {
            if (used[i]) continue;
            int lit = pCubeMin->Lits[i];
            if (lit == -1 || Abc_LitIsCompl(lit)) continue; // positive bits only
            int var = Abc_Lit2Var(lit);
            if (Vec_IntEntry(p->vIsAnyPred, var) > 0) continue;
            int predId = Vec_IntEntry(p->vNzMap, var);
            if (predId < 0) continue;
            int alreadyHasPred = 0;
            for (j = 0; j < pCubeMin->nLits; j++)
                if (pCubeMin->Lits[j] == Abc_Var2Lit(predId, 0)) { alreadyHasPred = 1; break; }
            if (alreadyHasPred) continue;
            Pdr_ManAddLiftGroupLit(&nGroups, predIds, groupKinds, groupSizes, groupLits, predId, 3, lit);
            used[i] = 1;
        }
    }

    if (nGroups == 0) return 0;
    if (nGroups > p->nMaxPred) p->nMaxPred = nGroups;

    mask = (nGroups == 64) ? ~0ULL : ((1ULL << nGroups) - 1ULL);

    while (mask != 0 && liftStep < 40)
    {
        Pdr_Set_t *pCand;
        Pdr_Set_t *pCtlPred = NULL;
        unsigned long long beforeCtl = p->rescueEpoch;
        int wantCtl = (p->pPars->fCtlLift && k >= 1 && p->nCtlDepth < SYMLIFT_MAX_CTL_DEPTH
                       && ctlTriesMask < SYMLIFT_MAX_CTL_TRIES_MASK
                       && ctlTriesTotal < SYMLIFT_MAX_CTL_TRIES_TOTAL);
        int confLim = p->pPars->nConfLimit ? p->pPars->nConfLimit : 5000;

        liftStep++;
        p->nLiftTries++;
        pCand = Pdr_ManBuildLiftedCube(pCubeMin, nGroups, predIds, groupSizes, groupLits, mask);
        if (Pdr_SetIsInit(pCand, -1))
        {
            Pdr_SetDeref(pCand);
            break;
        }

        RetValue = Pdr_ManCheckCube(p, k, pCand, wantCtl ? &pCtlPred : NULL, confLim, 0, 1);
        if (RetValue == -1)
        {
            if (pCtlPred) Pdr_SetDeref(pCtlPred);
            Pdr_SetDeref(pCand);
            // Only abort PDR if global timeout hit; otherwise gracefully abort speculative lift!
            if (p->timeToStop && Abc_Clock() > p->timeToStop)
                return -1;
            return 0;
        }

        if (RetValue == 1)
        {
            Pdr_Set_t *pCore;
            p->nLiftSucc++;
            if (rescuedThisCall) p->nCtlRescued++;
            for (g = 0; g < nGroups; g++)
            {
                if ((mask >> g) & 1ULL)
                {
                    Vec_IntAddToEntry(p->vPredSucc, predIds[g], 1);
                    if (groupKinds[g] == 1) p->nLiftNeq++;
                    else if (groupKinds[g] == 2) p->nLiftNcompl++;
                    else if (groupKinds[g] == 3) p->nLiftNz++;
                }
            }

            pCore = Pdr_ManReduceClause(p, k, pCand);
            if (pCore != NULL)
            {
                Pdr_SetDeref(pCand);
                pCand = pCore;
            }

            // Post-Lift Re-Generalization over all non-essential literals
            if (!p->pPars->fSkipGeneral && pCand->nLits > 1)
            {
                for (i = 0; i < pCand->nLits; i++)
                {
                    int savedLit = pCand->Lits[i];
                    if (Pdr_SetIsInit(pCand, i)) continue;
                    // If pCand contains a v_ncompl literal, preserve at least one other positive literal (s_live witness)
                    if (p->vIsAnyPred != NULL && !Abc_LitIsCompl(savedLit) && Vec_IntEntry(p->vIsAnyPred, Abc_Lit2Var(savedLit)) != 3)
                    {
                        int hasNc = 0, otherPosCnt = 0;
                        for (int ri = 0; ri < pCand->nLits; ri++)
                        {
                            if (ri == i) continue;
                            int rl = pCand->Lits[ri];
                            int rk = Vec_IntEntry(p->vIsAnyPred, Abc_Lit2Var(rl));
                            if (rk == 3 && !Abc_LitIsCompl(rl)) hasNc = 1;
                            else if (!Abc_LitIsCompl(rl)) otherPosCnt++;
                        }
                        if (hasNc && otherPosCnt == 0) continue;
                    }
                    pCand->Lits[i] = -1;
                    RetValue = Pdr_ManCheckCube(p, k, pCand, NULL, p->pPars->nConfLimit, 1, 1);
                    if (RetValue == -1)
                    {
                        pCand->Lits[i] = savedLit;
                        Pdr_SetDeref(pCand);
                        return -1;
                    }
                    if (RetValue == 1)
                    {
                        Pdr_Set_t *pTmp = pCand;
                        pCand = Pdr_SetCreateFrom(pTmp, i);
                        Pdr_SetDeref(pTmp);
                        p->nLiftRegenDrops++;
                        i--;
                    }
                    else
                        pCand->Lits[i] = savedLit;
                }
            }
            if (Pdr_SetIsInit(pCand, -1) ||
                Pdr_ManCheckCube(p, k, pCand, NULL, confLim, 0, 1) != 1)
            {
                Pdr_SetDeref(pCand);
                if (p->timeToStop && Abc_Clock() > p->timeToStop) return -1;
                return 0;
            }
            *ppOutCube = pCand;
            return 1;
        }

        // Witness-guided ordering only. Never count a missing driver as a bit.
        int missingDriver = 0;
        uint64_t D = 0;
        for (g = 0; g < nGroups; g++)
        {
            int groupHolds = 1;
            if (!((mask >> g) & 1ULL)) continue;
            for (m = 0; m < groupSizes[g]; m++)
            {
                int glit = groupLits[g][m];
                int val = Pdr_ManEvalLiFromSat(p, k, Abc_Lit2Var(glit));
                int want = !Abc_LitIsCompl(glit);
                if (val < 0) { missingDriver = 1; break; }
                if (val != want) { groupHolds = 0; break; }
            }
            if (!groupHolds) D |= (1ULL << g);
            if (missingDriver) { D = 0; break; }
        }

        // Theorem 3: Co-Inductive CTL-Guided Recursive Predicate Lifting
        if (wantCtl && pCtlPred != NULL && !Pdr_SetIsInit(pCtlPred, -1))
        {
            Pdr_Set_t *pSubPred = NULL;
            Pdr_Set_t *pCtlMin = NULL;
            int ctlRet;
            ctlTriesMask++;
            ctlTriesTotal++;
            p->nCtlAttempts++;
            p->nCtlDepth++;
            if (Pdr_ManCheckContainment(p, k, pCtlPred))
            {
                p->nCtlDepth--;
                Pdr_SetDeref(pCtlPred);
                Pdr_SetDeref(pCand);
                goto witness_drop;
            }
            ctlRet = Pdr_ManGeneralize(p, k - 1, pCtlPred, &pSubPred, &pCtlMin);
            p->nCtlDepth--;
            Pdr_SetDeref(pCtlPred);
            pCtlPred = NULL;
            if (ctlRet == -1)
            {
                if (pSubPred) Pdr_SetDeref(pSubPred);
                if (pCtlMin) Pdr_SetDeref(pCtlMin);
                Pdr_SetDeref(pCand);
                return -1;
            }
            if (ctlRet == 1 && pCtlMin != NULL)
            {
                p->nCtlBlocked++;
                Pdr_ManAddSoundLemmaAt(p, k, pCtlMin); // consumes ref
                rescuedThisCall = 1;
                Pdr_SetDeref(pCand);
                continue;
            }
            if (pSubPred) Pdr_SetDeref(pSubPred);
        }
        if (pCtlPred) Pdr_SetDeref(pCtlPred);
        Pdr_SetDeref(pCand);

    witness_drop:
        if (beforeCtl != p->rescueEpoch) continue;
        if (D == 0)
        {
            uint64_t lsb = mask & (~mask + 1ULL);
            mask &= ~lsb;
        }
        else if ((D & (D - 1ULL)) == 0)
        {
            int dropG = __builtin_ctzll(D);
            Vec_IntAddToEntry(p->vPredFail, predIds[dropG], 1);
            int popRem = __builtin_popcountll(mask) - 1;
            if (popRem > 0)
                p->nWitnessPruned += (popRem < 20 ? (1 << popRem) : (1 << 20));
            mask &= ~D;
        }
        else
        {
            int bestDrop = -1;
            double bestScore = -1.0;
            for (g = 0; g < nGroups; g++)
            {
                if (!((D >> g) & 1ULL)) continue;
                int f = Vec_IntEntry(p->vPredFail, predIds[g]);
                int s = Vec_IntEntry(p->vPredSucc, predIds[g]);
                double score = (double)(f + 1) / (double)(f + s + 2);
                // Prefer dropping speculative NZ/NCOMPL before NEQ on ties
                if (groupKinds[g] == 2) score += 0.05;
                if (groupKinds[g] == 3) score += 0.02;
                if (score > bestScore) { bestScore = score; bestDrop = g; }
            }
            if (bestDrop >= 0)
            {
                Vec_IntAddToEntry(p->vPredFail, predIds[bestDrop], 1);
                mask &= ~(1ULL << bestDrop);
                p->nWitnessPruned++;
            }
            else
                break;
        }
        ctlTriesMask = 0;
        rescuedThisCall = 0;
    }
    return 0;
}

// =========================================================================
// Theorem 6: Co-Inductive Tarski Word-Predicate GFP Closure (-U, Word-GFP)
// Simultaneously proves co-inductive sets of word-level predicates S* under
// context phi in 1 incremental SAT fixed-point loop (collapsing multi-register
// feedback loops like FP_DIV's 100-cycle divider loop into a single step!).
// =========================================================================
#define SYMLIFT_MAX_WGFP_PREDS 256

static Pdr_Set_t *Pdr_ManBuildPhiPlusPred(int *phiLits, int nPhi, int predReg)
{
    int i;
    Pdr_Set_t *pNew = (Pdr_Set_t *)ABC_ALLOC(char, sizeof(Pdr_Set_t) + (nPhi + 1) * sizeof(int));
    pNew->nLits = nPhi + 1;
    pNew->nTotal = nPhi + 1;
    pNew->nRefs = 1;
    pNew->Sign = 0;
    for (i = 0; i < nPhi; i++)
        pNew->Lits[i] = phiLits[i];
    pNew->Lits[nPhi] = Abc_Var2Lit(predReg, 0);
    Vec_IntSelectSort(pNew->Lits, pNew->nLits);
    for (i = 0; i < pNew->nLits; i++)
        pNew->Sign |= ((word)1) << (pNew->Lits[i] % 63);
    return pNew;
}

// =========================================================================
// Theorem 7: Bounded Speculative CTCI Blocker for Co-Inductive Word-GFP
// Attempts to block a Counterexample-to-Co-Induction (pRoot) at frame kMax
// using an isolated local obligation queue (never corrupting p->pQueue / p->pCex!).
// Returns 1 if pRoot is proved unreachable at frame kMax (adding all sound lemmas
// learned along the way!), or 0 if pRoot is reachable from Init or budget exhausted.
// =========================================================================
#define SYMLIFT_CTCI_MAX_STEPS 48
#define SYMLIFT_CTCI_MAX_Q 64

static int Pdr_ManTryBlockCtci(Pdr_Man_t *p, int kRoot, Pdr_Set_t *pRoot)
{
    Pdr_Set_t *qCubes[SYMLIFT_CTCI_MAX_Q];
    int qFrames[SYMLIFT_CTCI_MAX_Q];
    int qSize = 0, steps = 0, i, ret = 0;

    if (pRoot == NULL || kRoot < 1 || Pdr_SetIsInit(pRoot, -1))
        return 0;
    if (Pdr_ManCheckContainment(p, kRoot, pRoot))
        return 1;

    qCubes[qSize] = Pdr_SetRef(pRoot);
    qFrames[qSize] = kRoot;
    qSize++;

    while (qSize > 0 && steps < SYMLIFT_CTCI_MAX_STEPS)
    {
        if (p->timeToStop && Abc_Clock() > p->timeToStop)
            break;
        // Pop lowest-frame obligation (standard IC3 priority!)
        int best = 0;
        for (i = 1; i < qSize; i++)
            if (qFrames[i] < qFrames[best]) best = i;
        Pdr_Set_t *pCur = qCubes[best];
        int kCur = qFrames[best];
        qSize--;
        qCubes[best] = qCubes[qSize];
        qFrames[best] = qFrames[qSize];

        if (Pdr_ManCheckContainment(p, kCur, pCur))
        {
            Pdr_SetDeref(pCur);
            continue;
        }
        if (kCur == 0 || Pdr_SetIsInit(pCur, -1))
        {
            // Truly reachable from Init!
            Pdr_SetDeref(pCur);
            ret = 0;
            goto cleanup;
        }

        steps++;
        Pdr_Set_t *pPred = NULL, *pMin = NULL;
        int res = Pdr_ManGeneralize(p, kCur - 1, pCur, &pPred, &pMin);
        if (res == -1)
        {
            if (pPred) Pdr_SetDeref(pPred);
            if (pMin) Pdr_SetDeref(pMin);
            Pdr_SetDeref(pCur);
            ret = 0;
            goto cleanup;
        }
        if (res == 1 && pMin != NULL)
        {
            // Blocked at kCur! Add sound lemma and push forward
            Pdr_ManAddSoundLemmaAt(p, kCur, pMin); // consumes pMin ref
            if (kCur < kRoot && qSize < SYMLIFT_CTCI_MAX_Q)
            {
                // Re-enqueue pCur at kCur + 1 only if we haven't blocked it all the way to kCur
                // Wait: pCur itself was just blocked at kCur; only parent obligations remain!
            }
            Pdr_SetDeref(pCur);
        }
        else
        {
            // SAT -> predecessor pPred at kCur - 1
            if (pPred == NULL || kCur - 1 == 0 || Pdr_SetIsInit(pPred, -1))
            {
                if (pPred) Pdr_SetDeref(pPred);
                Pdr_SetDeref(pCur);
                ret = 0;
                goto cleanup;
            }
            if (qSize + 2 > SYMLIFT_CTCI_MAX_Q)
            {
                Pdr_SetDeref(pPred);
                Pdr_SetDeref(pCur);
                ret = 0;
                goto cleanup;
            }
            // Re-queue pCur at kCur AND push predecessor pPred at kCur - 1
            qCubes[qSize] = pCur;      qFrames[qSize] = kCur;      qSize++;
            qCubes[qSize] = pPred;     qFrames[qSize] = kCur - 1;  qSize++;
        }
    }
    ret = (qSize == 0) ? 1 : 0;

cleanup:
    for (i = 0; i < qSize; i++)
        Pdr_SetDeref(qCubes[i]);
    return ret;
}

static void Pdr_ManWordGfpOneContext(Pdr_Man_t *p, int kCheck, int kFrame, int *phiLits, int nPhi, int *allPreds, int nAllPreds)
{
    int active[SYMLIFT_MAX_WGFP_PREDS];
    int ctciTried[SYMLIFT_MAX_WGFP_PREDS];
    int nActive = 0;
    int i, j, iter, RetValue;
    int phiSymLits[32];
    int phiSymDiff = 0;
    int ctciBudget = 4;

    if (nPhi > 16 || nAllPreds < 2 || nAllPreds > SYMLIFT_MAX_WGFP_PREDS)
        return;
    if (p->timeToStop && Abc_Clock() > p->timeToStop)
        return;

    for (i = 0; i < nPhi; i++)
    {
        int reg = Abc_Lit2Var(phiLits[i]);
        int sreg = (p->vSymMap != NULL) ? Vec_IntEntry(p->vSymMap, reg) : reg;
        phiSymLits[i] = Abc_Var2Lit(sreg, Abc_LitIsCompl(phiLits[i]));
        if (phiSymLits[i] != phiLits[i]) phiSymDiff = 1;
    }

    for (i = 0; i < nAllPreds; i++)
    {
        int q = allPreds[i];
        int clash = 0;
        ctciTried[i] = 0;
        for (j = 0; j < nPhi; j++)
            if (Abc_Lit2Var(phiLits[j]) == q) { clash = 1; break; }
        if (clash) { active[i] = 0; continue; }
        Pdr_Set_t *pTest = Pdr_ManBuildPhiPlusPred(phiLits, nPhi, q);
        int already = Pdr_ManCheckContainment(p, kFrame, pTest);
        Pdr_SetDeref(pTest);
        if (already) { active[i] = 0; continue; }
        active[i] = 1;
        nActive++;
    }
    if (nActive < 2)
        return;

    p->nWordGfpCalls++;

    for (iter = 0; iter < 32 && nActive >= 2; iter++)
    {
        sat_solver *pSat = Pdr_ManFetchSolver(p, kCheck);
        int phiRoNeg[32], phiSymRoNeg[32], phiRiPos[32];
        int qRo[SYMLIFT_MAX_WGFP_PREDS], qsRo[SYMLIFT_MAX_WGFP_PREDS], qRi[SYMLIFT_MAX_WGFP_PREDS];
        int clBuf[40];
        int disjBuf[SYMLIFT_MAX_WGFP_PREDS + 4];
        int assumpBuf[40];
        int actLit, nDisj = 0;
        abctime Limit;

        if (p->timeToStop && Abc_Clock() > p->timeToStop)
            return;

        // 0. Lazily assert ACCC / Mux-ACCC for all active predicates BEFORE allocating actLit
        if (p->pPars->fAccc && p->nAcccRules > 0)
        {
            Pdr_Set_t *pTmp = (Pdr_Set_t *)ABC_ALLOC(char, sizeof(Pdr_Set_t) + nActive * sizeof(int));
            pTmp->nLits = 0; pTmp->nTotal = nActive; pTmp->nRefs = 1; pTmp->Sign = 0;
            for (i = 0; i < nAllPreds; i++)
                if (active[i]) pTmp->Lits[pTmp->nLits++] = Abc_Var2Lit(allPreds[i], 0);
            Pdr_ManEnsureAcccForCube(p, kCheck, pTmp);
            ABC_FREE(pTmp);
        }

        // 1. Pre-materialize ALL SAT vars BEFORE allocating actLit
        for (i = 0; i < nPhi; i++)
        {
            int reg = Abc_Lit2Var(phiLits[i]);
            int cpl = Abc_LitIsCompl(phiLits[i]);
            int vRo = Pdr_ObjSatVar(p, kCheck, 3, Saig_ManLo(p->pAig, reg));
            int vRi = Pdr_ObjSatVar(p, kCheck, 2 - cpl, Saig_ManLi(p->pAig, reg));
            phiRoNeg[i] = Abc_Var2Lit(vRo, 1 ^ cpl);
            phiRiPos[i] = Abc_Var2Lit(vRi, cpl);
            if (p->pPars->fUseSymmetry && phiSymDiff)
            {
                int sreg = Abc_Lit2Var(phiSymLits[i]);
                int vsRo = Pdr_ObjSatVar(p, kCheck, 3, Saig_ManLo(p->pAig, sreg));
                phiSymRoNeg[i] = Abc_Var2Lit(vsRo, 1 ^ cpl);
            }
            else
                phiSymRoNeg[i] = phiRoNeg[i];
        }
        for (i = 0; i < nAllPreds; i++)
        {
            if (!active[i]) continue;
            int q = allPreds[i];
            int sq = (p->vSymMap != NULL) ? Vec_IntEntry(p->vSymMap, q) : q;
            qRo[i] = Pdr_ObjSatVar(p, kCheck, 3, Saig_ManLo(p->pAig, q));
            qRi[i] = Pdr_ObjSatVar(p, kCheck, 2, Saig_ManLi(p->pAig, q));
            qsRo[i] = (p->pPars->fUseSymmetry && sq != q) ? Pdr_ObjSatVar(p, kCheck, 3, Saig_ManLo(p->pAig, sq)) : qRo[i];
        }

        // 2. Allocate ONE fresh activation literal
        actLit = Abc_Var2Lit(Pdr_ManFreeVar(p, kCheck), 0);
        Vec_IntAddToEntry(p->vActVars, kCheck, 1);

        // 3. Add LHS co-inductive family hypotheses: (~phi(x) | ~q(x) | act) & sigma-mirror
        for (i = 0; i < nAllPreds; i++)
        {
            if (!active[i]) continue;
            for (j = 0; j < nPhi; j++) clBuf[j] = phiRoNeg[j];
            clBuf[nPhi] = Abc_Var2Lit(qRo[i], 1);
            clBuf[nPhi + 1] = actLit;
            sat_solver_addclause(pSat, clBuf, clBuf + nPhi + 2);
            if (p->pPars->fUseSymmetry && (phiSymDiff || qsRo[i] != qRo[i]))
            {
                for (j = 0; j < nPhi; j++) clBuf[j] = phiSymRoNeg[j];
                clBuf[nPhi] = Abc_Var2Lit(qsRo[i], 1);
                clBuf[nPhi + 1] = actLit;
                sat_solver_addclause(pSat, clBuf, clBuf + nPhi + 2);
            }
            disjBuf[nDisj++] = Abc_Var2Lit(qRi[i], 0);
        }
        disjBuf[nDisj++] = actLit;
        sat_solver_addclause(pSat, disjBuf, disjBuf + nDisj);
        sat_solver_compress(pSat);

        // 4. Solve under assumptions phi(x') & ~act
        for (i = 0; i < nPhi; i++) assumpBuf[i] = phiRiPos[i];
        assumpBuf[nPhi] = Abc_LitNot(actLit);

        p->nCalls++;
        abctime clk = Abc_Clock();
        Limit = sat_solver_set_runtime_limit(pSat, Pdr_ManTimeLimit(p));
        RetValue = sat_solver_solve(pSat, assumpBuf, assumpBuf + nPhi + 1, 4000, 0, 0, 0);
        sat_solver_set_runtime_limit(pSat, Limit);
        clk = Abc_Clock() - clk;
        p->tSat += clk;

        if (RetValue == l_Undef)
            return;

        if (RetValue == l_False)
        {
            // UNSAT -> Theorem 6 certifies ALL active word predicates simultaneously!
            int added = 0;
            p->nCallsU++;
            p->tSatUnsat += clk;
            for (i = 0; i < nAllPreds; i++)
            {
                if (!active[i]) continue;
                Pdr_Set_t *pNew = Pdr_ManBuildPhiPlusPred(phiLits, nPhi, allPreds[i]);
                if (Pdr_SetIsInit(pNew, -1) || Pdr_ManCheckContainment(p, kFrame, pNew))
                {
                    Pdr_SetDeref(pNew);
                    continue;
                }
                for (j = 0; j < pNew->nLits; j++)
                {
                    int rr = Abc_Lit2Var(pNew->Lits[j]);
                    if ((Vec_IntEntry(p->vPrio, rr) >> p->nPrioShift) == 0)
                        p->nAbsFlops++;
                    Vec_IntAddToEntry(p->vPrio, rr, 1 << p->nPrioShift);
                }
                Vec_VecPush(p->vClauses, kFrame, pNew);
                p->nCubes++;
                for (j = 1; j <= kFrame; j++)
                    Pdr_ManSolverAddClause(p, j, pNew);
                added++;
            }
            if (added > 0)
            {
                p->nWordGfpSucc++;
                p->nWordGfpClauses += added;
            }
            return;
        }

        // SAT -> Collect violated predicates! Try Theorem 7 CTCI rescue before dropping!
        p->nCallsS++;
        p->tSatSat += clk;
        int violIdx[SYMLIFT_MAX_WGFP_PREDS];
        int nViol = 0;
        for (i = 0; i < nAllPreds; i++)
        {
            if (!active[i]) continue;
            if ((sat_solver_var_value(pSat, qRi[i]) & 1) == 1)
                violIdx[nViol++] = i;
        }
        if (nViol == 0)
            break;

        // Theorem 7 CTCI Rescue: trigger at kCheck >= 5 (after basic shallow lemmas exist,
        // avoiding wasted early CTCI on shallow FSMs like Cache while breaking deep loops like FP_DIV!)
        if (ctciBudget > 0 && kCheck >= 5 && nViol <= 12)
        {
            Pdr_Set_t *pCtciList[12];
            int nCtci = 0;
            // Extract ternary-sim predecessors BEFORE any recursive SAT call overwrites pSat's model!
            for (int vi = 0; vi < nViol && nCtci < 3; vi++)
            {
                int idx = violIdx[vi];
                if (ctciTried[idx]) continue;
                Pdr_Set_t *pCandQ = Pdr_ManBuildPhiPlusPred(phiLits, nPhi, allPreds[idx]);
                Pdr_Set_t *pCtci = Pdr_ManTernarySim(p, kCheck, pCandQ);
                Pdr_SetDeref(pCandQ);
                if (pCtci != NULL && !Pdr_SetIsInit(pCtci, -1))
                {
                    ctciTried[idx] = 1;
                    pCtciList[nCtci++] = pCtci;
                }
                else if (pCtci != NULL)
                    Pdr_SetDeref(pCtci);
            }
            unsigned long long beforeCtci = p->rescueEpoch;
            int rescued = 0;
            for (int ci = 0; ci < nCtci; ci++)
            {
                if (!rescued && beforeCtci == p->rescueEpoch && ctciBudget > 0)
                {
                    ctciBudget--;
                    if (Pdr_ManTryBlockCtci(p, kCheck, pCtciList[ci]))
                        rescued = 1;
                }
                Pdr_SetDeref(pCtciList[ci]);
            }
            if (rescued || beforeCtci != p->rescueEpoch)
                continue; // Re-test EXACT same active set S with strengthened F_{kCheck}!
        }

        // Standard Tarski Witness Shrink: drop all violated predicates from active[]
        for (int vi = 0; vi < nViol; vi++)
        {
            active[violIdx[vi]] = 0;
            nActive--;
        }
    }
}

static void Pdr_ManRunFrameWordGfp(Pdr_Man_t *p, int kCheck, int kFrame)
{
    int allPreds[SYMLIFT_MAX_WGFP_PREDS];
    int nAllPreds = 0;
    int sharedNeg[8], sharedCnt[8];
    int nShared = 0;
    int nzGuards[8];
    int nNzG = 0;
    int i, j, f;

    if (!p->pPars->fWordGfp || p->pPars->pRelFileName == NULL || p->vIsAnyPred == NULL || kCheck < 1)
        return;

    int nRegs = Aig_ManRegNum(p->pAig);
    // Demand-driven predicate selection: if total v_neq predicates > 32 (e.g. large CPUs like Sodor/Rocket),
    // wait until kCheck >= 8 (so shallow CPU proofs finish without extra GFP overhead) and restrict to touched predicates!
    int totalNeq = 0;
    for (i = 0; i < nRegs; i++)
        if (Vec_IntEntry(p->vIsAnyPred, i) == 1) totalNeq++;
    if (totalNeq < 2)
        return;
    if (totalNeq > 32 && kCheck < 8)
        return;
    // Skip Word-GFP when lifting hasn't seen any failed lifts yet (e.g., easy benchmarks like Multiplier/RSA)
    if (p->nLiftTries <= p->nLiftSucc + 2)
        return;

    for (i = 0; i < nRegs && nAllPreds < SYMLIFT_MAX_WGFP_PREDS; i++)
    {
        if (Vec_IntEntry(p->vIsAnyPred, i) != 1)
            continue;
        if (totalNeq > 32 && Vec_IntEntry(p->vPrio, i) == 0)
            continue;
        allPreds[nAllPreds++] = i;
    }
    if (nAllPreds < 2)
        return;

    // Automatically extract active shared negative guards (e.g. ~assume_1_violate) & active v_nz guards from frames
    for (f = 1; f <= kCheck; f++)
    {
        Vec_Ptr_t *vArr = Vec_VecEntry(p->vClauses, f);
        Pdr_Set_t *pC;
        int ci;
        Vec_PtrForEachEntry(Pdr_Set_t *, vArr, pC, ci)
        {
            for (j = 0; j < pC->nLits; j++)
            {
                int lit = pC->Lits[j];
                int reg = Abc_Lit2Var(lit);
                int kind = Vec_IntEntry(p->vIsAnyPred, reg);
                if (Abc_LitIsCompl(lit) && kind == 0 && p->vSymMap != NULL && Vec_IntEntry(p->vSymMap, reg) == reg)
                {
                    int found = -1;
                    for (int s = 0; s < nShared; s++) if (sharedNeg[s] == lit) { found = s; break; }
                    if (found >= 0) sharedCnt[found]++;
                    else if (nShared < 8) { sharedNeg[nShared] = lit; sharedCnt[nShared] = 1; nShared++; }
                }
                else if (!Abc_LitIsCompl(lit) && kind == 2)
                {
                    int found = 0;
                    for (int s = 0; s < nNzG; s++) if (nzGuards[s] == lit) { found = 1; break; }
                    if (!found && nNzG < 4) nzGuards[nNzG++] = lit;
                }
            }
        }
    }

    // Pick top shared negative guard by frequency
    int topShared = -1, topCnt = -1;
    for (i = 0; i < nShared; i++)
        if (sharedCnt[i] > topCnt) { topCnt = sharedCnt[i]; topShared = sharedNeg[i]; }

    // 1. Shared-assumption guarded word equality (phi = {~assume_violate}), or empty if no shared guard
    if (topShared >= 0)
    {
        int phi1[2];
        phi1[0] = topShared;
        Pdr_ManWordGfpOneContext(p, kCheck, kFrame, phi1, 1, allPreds, nAllPreds);

        // 2. Conditional non-interference word equality (phi = {~assume_violate, v_nz(w)})
        for (i = 0; i < nNzG; i++)
        {
            phi1[1] = nzGuards[i];
            Pdr_ManWordGfpOneContext(p, kCheck, kFrame, phi1, 2, allPreds, nAllPreds);
        }
    }
    else
    {
        Pdr_ManWordGfpOneContext(p, kCheck, kFrame, NULL, 0, allPreds, nAllPreds);
    }
}
"""

replace_once(
    DEV / "src/proof/pdr/pdrCore.c",
    """int Pdr_ManGeneralize(Pdr_Man_t *p, int k, Pdr_Set_t *pCube, Pdr_Set_t **ppPred, Pdr_Set_t **ppCubeMin)""",
    symlift_v3_core + "\nint Pdr_ManGeneralize(Pdr_Man_t *p, int k, Pdr_Set_t *pCube, Pdr_Set_t **ppPred, Pdr_Set_t **ppCubeMin)",
)

replace_once(
    DEV / "src/proof/pdr/pdrCore.c",
    """    if (p->pPars->pRelFileName != NULL && p->pPars->fPredicateReplace)
    {
        if (!p->pPars->fIterativePredicate && !p->pPars->fExhaustivePredicate)""",
    """    if (p->pPars->pRelFileName != NULL && p->pPars->fWitnessLift)
    {
        RetValue = Pdr_ManWitnessPredicateLift(p, k, pCubeMin, &pCubePredicate);
        if (RetValue == -1)
        {
            Pdr_SetDeref(pCubeMin);
            if (keep) Hash_IntFree(keep);
            return -1;
        }
        if (RetValue == 1 && pCubePredicate != NULL)
        {
            Pdr_SetDeref(pCubeMin);
            pCubeMin = pCubePredicate;
            p->nPCubes++;
        }
    }
    else if (p->pPars->pRelFileName != NULL && p->pPars->fPredicateReplace)
    {
        if (!p->pPars->fIterativePredicate && !p->pPars->fExhaustivePredicate)""",
)

replace_once(
    DEV / "src/proof/pdr/pdrCore.c",
    """        // push clauses into this timeframe
        RetValue = Pdr_ManPushClauses(p);""",
    """        // SymLift-IC3 M5 (-U): Co-inductive Tarski Word-Predicate GFP Closure
        if (p->pPars->fWordGfp && iFrame >= 2)
            Pdr_ManRunFrameWordGfp(p, iFrame - 1, iFrame);

        // push clauses into this timeframe
        RetValue = Pdr_ManPushClauses(p);""",
)

replace_once(
    DEV / "src/proof/pdr/pdrCore.c",
    """            if (!p->pPars->fSilent)
                Pdr_ManVerifyInvariant(p);""",
    """            if (!p->pPars->fSilent)
            {
                abctime startCheck = Abc_Clock();
                Pdr_ManVerifyInvariant(p);
                p->tInternalInv += Abc_Clock() - startCheck;
            }""",
)

replace_once(
    DEV / "src/proof/pdr/pdrCore.c",
    """    RetValue = Pdr_ManSolveInt(p);
    if (RetValue == 0)""",
    """    RetValue = Pdr_ManSolveInt(p);
    if (!pPars->fSilent)
        Abc_Print(1, "PdrTiming: search_s=%.6f internal_check_s=%.6f frames=%d frame_clauses=%d\\n",
                  (double)(Abc_Clock() - clk - p->tInternalInv) / CLOCKS_PER_SEC,
                  (double)p->tInternalInv / CLOCKS_PER_SEC,
                  Vec_PtrSize(p->vSolvers) - 1, Vec_VecSizeSize(p->vClauses));
    if (RetValue == 0)""",
)

# -------------------------------------------------------------------------
# 6. abc.c: wire -O, -W, -K, -A, -U CLI flags
# -------------------------------------------------------------------------
replace_once(
    DEV / "src/base/abci/abc.c",
    'while ((c = Extra_UtilGetopt(argc, argv, "MFCDQTHGSLIPREXaxrmuyfqipdegjonctkvwzhslb")) != EOF)',
    'while ((c = Extra_UtilGetopt(argc, argv, "MFCDQTHGSLIPREXOWKAUaxrmuyfqipdegjonctkvwzhslb")) != EOF)',
)

replace_once(
    DEV / "src/base/abci/abc.c",
    """        case 'X':
            pPars->fExhaustivePredicate ^= 1;
            break;""",
    """        case 'X':
            pPars->fExhaustivePredicate ^= 1;
            break;
        case 'O':
            pPars->fOrbitInd ^= 1;
            break;
        case 'W':
            pPars->fWitnessLift ^= 1;
            break;
        case 'K':
            pPars->fCtlLift ^= 1;
            break;
        case 'A':
            pPars->fAccc ^= 1;
            break;
        case 'U':
            pPars->fWordGfp ^= 1;
            break;""",
)

print("All SymLift-IC3 v7 (-O -W -K -A -U) patches applied cleanly to", DEV)
