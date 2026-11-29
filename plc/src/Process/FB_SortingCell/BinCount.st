// Parts placed in a bin (for the production statistics).
METHOD BinCount : UINT
VAR_INPUT
    eBin : E_Bin;
END_VAR

BinCount := aBins[eBin].uiCount;
