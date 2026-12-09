const Inspection = require('../models/Inspection');
const Scan = require('../models/Scan');
const Complaint = require('../models/Complaint');
const LabResult = require('../models/LabResult');
const {
    resolveScanDishName,
    formatCustomerBacteriaResult,
} = require('../utils/scanReviewHelper');

const QUEUE_NAMES = ['Pending Review', 'In Review', 'Completed'];
const VALID_MODES = ['Photo review', 'On-site inspection'];

const findScanReviewByIdOrScanId = async (id) => {
    if (!id) return null;
    let inspection = await Inspection.findOne({ _id: id, reviewType: 'scan_review' });
    if (!inspection) {
        inspection = await Inspection.findOne({ scanId: id, reviewType: 'scan_review' });
    }
    return inspection;
};

const buildQueueSummaryRow = (insp, scanMap, complaintMap) => {
    const scan = scanMap.get(String(insp.scanId)) || null;
    const reasons = Array.isArray(insp.reasons) && insp.reasons.length > 0
        ? insp.reasons
        : ['Review requested'];

    const complaintCategories = [];
    for (const cid of insp.complaintIds || []) {
        const comp = complaintMap.get(String(cid));
        if (comp && comp.issueCategory) {
            complaintCategories.push(comp.issueCategory);
        }
    }

    return {
        _id: insp._id,
        scanId: insp.scanId,
        dishName: insp.dishName || resolveScanDishName(scan || {}),
        scanDate: insp.scanDate || scan?.createdAt || insp.createdAt,
        reasons,
        primaryReason: reasons[0],
        reviewQueueStatus: insp.reviewQueueStatus || 'Pending Review',
        complaintCount: Number(insp.complaintCount || (insp.complaintIds || []).length || 0),
        complaintCategories,
        flaggedForOnSite: Boolean(insp.flaggedForOnSite),
        inspectionMode: insp.inspectionMode || null,
        inspectorOfficerId: insp.inspectorOfficerId || null,
        finding: insp.finding || null,
        followUpAction: insp.followUpAction || null,
        reviewedAt: insp.reviewedAt || null,
        createdAt: insp.createdAt,
        updatedAt: insp.updatedAt,
    };
};

// @desc    Get Pending Review, In Review, and Completed queues for verified inspectors
// @route   GET /api/officers/reviews
// @access  Private (Verified Inspector / Admin only)
exports.listReviewQueues = async (req, res, next) => {
    try {
        const statusFilter = typeof req.query.status === 'string' && QUEUE_NAMES.includes(req.query.status)
            ? req.query.status
            : null;

        const inspections = await Inspection.find({ reviewType: 'scan_review' }).sort({ createdAt: -1 });
        const scanIds = inspections.map((i) => i.scanId).filter(Boolean);
        const complaintIds = inspections.flatMap((i) => i.complaintIds || []).filter(Boolean);

        const [scans, complaints] = await Promise.all([
            scanIds.length > 0 ? Scan.find({ _id: { $in: scanIds } }) : [],
            complaintIds.length > 0 ? Complaint.find({ _id: { $in: complaintIds } }) : [],
        ]);

        const scanMap = new Map(scans.map((s) => [String(s._id), s]));
        const complaintMap = new Map(complaints.map((c) => [String(c._id), c]));

        const queues = {
            'Pending Review': [],
            'In Review': [],
            Completed: [],
        };

        const rows = [];
        for (const insp of inspections) {
            const row = buildQueueSummaryRow(insp, scanMap, complaintMap);
            const bucket = QUEUE_NAMES.includes(row.reviewQueueStatus)
                ? row.reviewQueueStatus
                : 'Pending Review';
            queues[bucket].push(row);
            if (!statusFilter || row.reviewQueueStatus === statusFilter) {
                rows.push(row);
            }
        }

        res.json({
            success: true,
            data: {
                queues,
                counts: {
                    pendingReview: queues['Pending Review'].length,
                    inReview: queues['In Review'].length,
                    completed: queues.Completed.length,
                    total: inspections.length,
                },
                items: rows,
            },
        });
    } catch (error) {
        next(error);
    }
};

const loadInspectionDetailBundle = async (inspection) => {
    const [scan, linkedComplaints, directLabResult] = await Promise.all([
        inspection.scanId ? Scan.findById(inspection.scanId) : null,
        Complaint.find(
            inspection.complaintIds && inspection.complaintIds.length > 0
                ? { $or: [{ _id: { $in: inspection.complaintIds } }, { scanId: inspection.scanId }] }
                : { scanId: inspection.scanId }
        ).sort({ createdAt: -1 }),
        inspection.linkedLabResultId
            ? LabResult.findById(inspection.linkedLabResultId)
            : (inspection.scanId ? LabResult.findOne({ analysisId: inspection.scanId }) : null),
    ]);

    const scanObj = scan ? (typeof scan.toObject === 'function' ? scan.toObject() : { ...scan }) : null;

    return {
        inspection: typeof inspection.toObject === 'function' ? inspection.toObject() : { ...inspection },
        scan: scanObj
            ? {
                _id: scanObj._id,
                userId: scanObj.userId,
                image: scanObj.image,
                detectedFood: scanObj.detectedFood,
                category: scanObj.category,
                confidence: scanObj.confidence,
                createdAt: scanObj.createdAt,
                qualityScore: scanObj.qualityScore ?? null,
                defectScore: scanObj.defectScore ?? null,
                userFeedbackScore: scanObj.userFeedbackScore ?? null,
                finalQualityScore: scanObj.finalQualityScore ?? null,
                qualityDisplayMode: scanObj.qualityDisplayMode || null,
                assessmentDifference: scanObj.assessmentDifference || null,
                customerAssessment: scanObj.customerAssessment || {
                    tasteRating: null,
                    overallQualityRating: null,
                },
                riceChickenVisualCheck: scanObj.riceChickenVisualCheck || null,
                riceAnalysis: scanObj.riceAnalysis || null,
                chickenAppearance: scanObj.chickenAppearance || null,
                visibleIssues: scanObj.visibleIssues || [],
                visualAssessmentStatus: scanObj.visualAssessmentStatus || null,
                hygieneNote: scanObj.hygieneNote || 'A photo cannot verify hygiene or detect bacteria.',
            }
            : null,
        complaints: (linkedComplaints || []).map((c) => ({
            _id: c._id,
            complaintId: c.complaintId,
            issueCategory: c.issueCategory,
            description: c.description,
            status: c.status,
            createdAt: c.createdAt,
        })),
        labResult: formatCustomerBacteriaResult(directLabResult),
    };
};

// @desc    Get single scan inspection detail for verified inspector
// @route   GET /api/officers/reviews/:id
// @access  Private (Verified Inspector / Admin only)
exports.getReviewDetail = async (req, res, next) => {
    try {
        const inspection = await findScanReviewByIdOrScanId(req.params.id);
        if (!inspection) {
            return res.status(404).json({
                success: false,
                message: 'Assigned inspection record not found.',
            });
        }

        const bundle = await loadInspectionDetailBundle(inspection);
        res.json({
            success: true,
            data: bundle,
        });
    } catch (error) {
        next(error);
    }
};

const resolveLabResultPayload = async ({ labResultPayload, scanId }) => {
    if (!labResultPayload || typeof labResultPayload !== 'object') {
        return null;
    }
    const testType = typeof labResultPayload.testType === 'string' ? labResultPayload.testType.trim() : '';
    const resultText = typeof labResultPayload.result === 'string' ? labResultPayload.result.trim() : '';
    const measuredValue = typeof labResultPayload.measuredValue === 'string' ? labResultPayload.measuredValue.trim() : '';
    if (!testType || (!resultText && !measuredValue)) {
        return null;
    }

    const sampleId = typeof labResultPayload.sampleId === 'string' && labResultPayload.sampleId.trim()
        ? labResultPayload.sampleId.trim()
        : `LAB-${Date.now()}-${Math.floor(100 + Math.random() * 900)}`;

    const created = await LabResult.create({
        sampleId,
        analysisId: scanId,
        testType,
        measuredValue: measuredValue || null,
        referenceLimit: typeof labResultPayload.referenceLimit === 'string' ? labResultPayload.referenceLimit.trim() || null : null,
        result: resultText || null,
        laboratory: typeof labResultPayload.laboratory === 'string' ? labResultPayload.laboratory.trim() || null : null,
        verificationStatus: 'VERIFIED',
        reportReference: typeof labResultPayload.reportReference === 'string' ? labResultPayload.reportReference.trim() || null : null,
        testDate: labResultPayload.testDate ? new Date(labResultPayload.testDate) : new Date(),
    });
    return created;
};

// @desc    Start or complete a scan inspection review
// @route   PATCH /api/officers/reviews/:id
// @access  Private (Verified Inspector / Admin only)
exports.updateReview = async (req, res, next) => {
    try {
        const inspection = await findScanReviewByIdOrScanId(req.params.id);
        if (!inspection) {
            return res.status(404).json({
                success: false,
                message: 'Assigned inspection record not found.',
            });
        }

        const body = req.body || {};
        const action = typeof body.action === 'string' ? body.action.trim().toLowerCase() : '';
        const targetStatus = body.reviewQueueStatus || (action === 'complete' ? 'Completed' : (action === 'start' ? 'In Review' : inspection.reviewQueueStatus));

        if (!QUEUE_NAMES.includes(targetStatus)) {
            return res.status(400).json({
                success: false,
                message: 'Invalid review status.',
            });
        }

        const officerId = req.verifiedOfficer?.officerId || req.user.officerId;
        inspection.inspectorOfficerId = officerId;
        inspection.inspectorUserId = req.user._id;

        if (body.inspectionMode !== undefined && body.inspectionMode !== null && body.inspectionMode !== '') {
            if (!VALID_MODES.includes(body.inspectionMode)) {
                return res.status(400).json({
                    success: false,
                    message: 'Inspection mode must be either "Photo review" or "On-site inspection".',
                });
            }
            inspection.inspectionMode = body.inspectionMode;
        }

        if (body.flaggedForOnSite !== undefined) {
            inspection.flaggedForOnSite = Boolean(body.flaggedForOnSite);
        }

        if (typeof body.internalNotes === 'string') {
            inspection.internalNotes = body.internalNotes.trim() || null;
        }
        if (typeof body.finding === 'string') {
            inspection.finding = body.finding.trim() || null;
        }
        if (typeof body.supportingObservation === 'string') {
            inspection.supportingObservation = body.supportingObservation.trim() || null;
        }
        if (typeof body.followUpAction === 'string') {
            inspection.followUpAction = body.followUpAction.trim() || null;
        }

        if (targetStatus === 'In Review') {
            inspection.reviewQueueStatus = 'In Review';
            if (!inspection.startedAt) {
                inspection.startedAt = new Date();
            }
        } else if (targetStatus === 'Completed') {
            if (!VALID_MODES.includes(inspection.inspectionMode)) {
                return res.status(400).json({
                    success: false,
                    message: 'Select either "Photo review" or "On-site inspection" before completing the review.',
                });
            }
            if (!inspection.finding || !inspection.supportingObservation || !inspection.followUpAction) {
                return res.status(400).json({
                    success: false,
                    message: 'Finding, supporting observation, and follow-up action are required to complete the review.',
                });
            }

            if (inspection.inspectionMode === 'On-site inspection') {
                inspection.flaggedForOnSite = true;
            }

            if (body.labResult) {
                const labDoc = await resolveLabResultPayload({
                    labResultPayload: body.labResult,
                    scanId: inspection.scanId,
                });
                if (labDoc && labDoc._id) {
                    inspection.linkedLabResultId = labDoc._id;
                }
            }

            inspection.reviewQueueStatus = 'Completed';
            if (!inspection.startedAt) {
                inspection.startedAt = new Date();
            }
            inspection.reviewedAt = new Date();
        } else {
            inspection.reviewQueueStatus = targetStatus;
        }

        await inspection.save();

        // Sync review queue status metadata ONLY on Scan (never overwrite qualityScore, finalQualityScore, user ratings, or AI visual check)
        if (inspection.scanId) {
            await Scan.updateOne(
                { _id: inspection.scanId },
                {
                    inspectionId: inspection._id,
                    inspectorReviewStatus: inspection.reviewQueueStatus,
                }
            );
        }

        // Sync linked Complaint status
        if (inspection.reviewQueueStatus === 'In Review') {
            await Complaint.updateMany(
                {
                    $or: [
                        ...(inspection.complaintIds && inspection.complaintIds.length > 0
                            ? [{ _id: { $in: inspection.complaintIds } }]
                            : []),
                        ...(inspection.scanId ? [{ scanId: inspection.scanId }] : []),
                    ],
                },
                { status: 'UNDER REVIEW' }
            );
        } else if (inspection.reviewQueueStatus === 'Completed') {
            await Complaint.updateMany(
                {
                    $or: [
                        ...(inspection.complaintIds && inspection.complaintIds.length > 0
                            ? [{ _id: { $in: inspection.complaintIds } }]
                            : []),
                        ...(inspection.scanId ? [{ scanId: inspection.scanId }] : []),
                    ],
                },
                { status: 'RESOLVED' }
            );
        }

        const bundle = await loadInspectionDetailBundle(inspection);
        res.json({
            success: true,
            message: `Inspection ${inspection.reviewQueueStatus.toLowerCase()}.`,
            data: bundle,
        });
    } catch (error) {
        next(error);
    }
};
