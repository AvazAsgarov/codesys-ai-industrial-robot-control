// Writes recipe iIndex (GVL_Recipe_Cell) to the process parameters (GVL_Params).
// Same fields as the generated PRG_Recipe_Cell, but called only after the role and state checks.
METHOD PRIVATE ApplyRecipe
VAR_INPUT
    iIndex : INT;
END_VAR

GVL_Params.lrBeltSpeed := GVL_Recipe_Cell.aRecipes[iIndex].lrBeltSpeed;
GVL_Params.lrApproachHeight := GVL_Recipe_Cell.aRecipes[iIndex].lrApproachHeight;
GVL_Params.lrPickDepth := GVL_Recipe_Cell.aRecipes[iIndex].lrPickDepth;
GVL_Params.lrLinVelocity := GVL_Recipe_Cell.aRecipes[iIndex].lrLinVelocity;
GVL_Params.lrLinAccel := GVL_Recipe_Cell.aRecipes[iIndex].lrLinAccel;
GVL_Params.lrLinJerk := GVL_Recipe_Cell.aRecipes[iIndex].lrLinJerk;
GVL_Params.lrPtpVelFactor := GVL_Recipe_Cell.aRecipes[iIndex].lrPtpVelFactor;
GVL_Params.rConfidenceThreshold := GVL_Recipe_Cell.aRecipes[iIndex].rConfidenceThreshold;
GVL_Params.tDecisionDeadline := GVL_Recipe_Cell.aRecipes[iIndex].tDecisionDeadline;
GVL_Params.tVacuumTimeout := GVL_Recipe_Cell.aRecipes[iIndex].tVacuumTimeout;
GVL_Params.lrFollowErrWarn := GVL_Recipe_Cell.aRecipes[iIndex].lrFollowErrWarn;
GVL_Params.lrFollowErrFault := GVL_Recipe_Cell.aRecipes[iIndex].lrFollowErrFault;
GVL_Params.tFeedbackTimeout := GVL_Recipe_Cell.aRecipes[iIndex].tFeedbackTimeout;
GVL_Params.iActiveRecipe := iIndex;
