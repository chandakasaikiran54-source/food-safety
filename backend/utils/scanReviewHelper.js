const mongoose = require('mongoose');
const Inspection = require('../models/Inspection');
const LabResult = require('../models/LabResult');

const resolveScanDishName = (scan = {}) => {
    return (
        scan.detectedFood ||
        scan.category ||
        (scan.biryaniVariant && scan.biryaniVariant.predictedStyle && scan.biryaniVariant.predictedStyle !== 'Unknown'
            ? scan.biryaniVariant.predictedStyle
            : null) ||
        'Food Item'
    );
};

const canQueryModel = (Model) =>
    Boolean(
        Model &&
        mongoose.connection &&
        mongoose.connection.readyState === 1 &&
        (mongoose.connection.db || Object.prototype.hasOwnProperty.call(Model, 'find'))
    );

const extractAiReviewReasons = (scan = {}) => {
    const reasons = [];
    let flaggedForOnSite = false;

    const rc = scan.riceChickenVisualCheck || {};
    if (rc.rice && rc.rice.status === 'Visible concern') {
        const obs = (rc.rice.observation || '').trim();
        reasons.push(obs ? `AI rice visual concern: ${obs}` : 'AI rice visual concern detected');
        if (/foreign|object|debris|stone|insect|hair|plastic/i.test(obs)) {
            flaggedForOnSite = true;
        }
    }

    if (rc.chicken && rc.chicken.status === 'Visible concern') {
        const obs = (rc.chicken.observation || '').trim();
        reasons.push(obs ? `AI chicken visual concern: ${obs}` : 'AI chicken visual concern detected');
    }

    if (
        reasons.length === 0 &&
        scan.isFood !== false &&
        (scan.visualAssessmentStatus === 'POTENTIAL_VISUAL_CONCERN' ||
            (typeof scan.defectScore === 'number' && Number.isFinite(scan.defectScore) && scan.defectScore >= 35))
    ) {
        const firstIssue = Array.isArray(scan.visibleIssues) && scan.visibleIssues.length > 0
            ? String(scan.visibleIssues[0]).trim()
            : '';
        reasons.push(
            firstIssue
                ? `Supported AI visual concern: ${firstIssue}`
                : 'Supported AI visual concern detected'
        );
    }

    return {
        shouldQueue: reasons.length > 0,
        reasons,
        flaggedForOnSite,
    };
};

const formatCustomerBacteriaResult = (labResult) => {
    if (!labResult || !labResult.testType) return null;
    if (!labResult.result && !labResult.measuredValue) return null;
    return {
        testType: labResult.testType,
        measuredValue: labResult.measuredValue || null,
        referenceLimit: labResult.referenceLimit || null,
        result: labResult.result || null,
        laboratory: labResult.laboratory || null,
        verificationStatus: labResult.verificationStatus || 'VERIFIED',
        reportReference: labResult.reportReference || null,
        testDate: labResult.testDate || null,
    };
};

const buildCustomerInspectorReview = (inspection, labResult = null) => {
    if (!inspection) {
        return {
            status: 'Not requested',
            reviewId: null,
            inspectionMode: null,
            finding: null,
            followUpAction: null,
            reviewedAt: null,
            flaggedForOnSite: false,
            complaintCount: 0,
            bacteriaResult: null,
        };
    }

    const status = inspection.reviewQueueStatus || 'Pending Review';
    const isCompleted = status === 'Completed';

    return {
        status,
        reviewId: inspection._id,
        inspectionMode: isCompleted ? (inspection.inspectionMode || null) : null,
        finding: isCompleted ? (inspection.finding || null) : null,
        followUpAction: isCompleted ? (inspection.followUpAction || null) : null,
        reviewedAt: isCompleted ? (inspection.reviewedAt || null) : null,
        flaggedForOnSite: Boolean(inspection.flaggedForOnSite),
        complaintCount: Number(inspection.complaintCount || 0),
        // Bacteria result is NEVER inferred from photo or review alone; only a documented linked LabResult appears
        bacteriaResult: formatCustomerBacteriaResult(labResult),
    };
};

const mergeReasons = (existing = [], incoming = []) => {
    const out = [];
    const seen = new Set();
    for (const item of [...existing, ...incoming]) {
        const text = typeof item === 'string' ? item.trim() : '';
        if (!text || seen.has(text)) continue;
        seen.add(text);
        out.push(text);
    }
    return out;
};

const ensureScanReviewInspection = async ({
    scan,
    reasons = [],
    complaintId = null,
    flaggedForOnSite = false,
}) => {
    if (!scan || !scan._id) {
        throw new Error('Valid scan document is required to enqueue an inspection.');
    }

    const dishName = resolveScanDishName(scan);
    const scanDate = scan.createdAt ? new Date(scan.createdAt) : new Date();
    const incomingReasons = Array.isArray(reasons) ? reasons : [reasons].filter(Boolean);

    if (!canQueryModel(Inspection)) {
        return null;
    }

    let inspection = await Inspection.findOne({ reviewType: 'scan_review', scanId: scan._id });

    if (!inspection) {
        try {
            inspection = await Inspection.create({
                reviewType: 'scan_review',
                scanId: scan._id,
                customerUserId: scan.userId || null,
                dishName,
                scanDate,
                reviewQueueStatus: 'Pending Review',
                reasons: mergeReasons([], incomingReasons),
                complaintIds: complaintId ? [complaintId] : [],
                complaintCount: complaintId ? 1 : 0,
                flaggedForOnSite: Boolean(flaggedForOnSite),
            });
        } catch (err) {
            if (err && err.code === 11000) {
                inspection = await Inspection.findOne({ reviewType: 'scan_review', scanId: scan._id });
            } else {
                throw err;
            }
        }
    }

    if (inspection) {
        let dirty = false;
        const mergedReasons = mergeReasons(inspection.reasons || [], incomingReasons);
        if (mergedReasons.length !== (inspection.reasons || []).length) {
            inspection.reasons = mergedReasons;
            dirty = true;
        }
        if (complaintId) {
            const existingIds = (inspection.complaintIds || []).map((id) => String(id));
            if (!existingIds.includes(String(complaintId))) {
                inspection.complaintIds = [...(inspection.complaintIds || []), complaintId];
                inspection.complaintCount = inspection.complaintIds.length;
                dirty = true;
            }
        }
        if (flaggedForOnSite && !inspection.flaggedForOnSite) {
            inspection.flaggedForOnSite = true;
            dirty = true;
        }
        if (!inspection.dishName && dishName) {
            inspection.dishName = dishName;
            dirty = true;
        }
        if (!inspection.scanDate && scanDate) {
            inspection.scanDate = scanDate;
            dirty = true;
        }
        if (dirty) {
            await inspection.save();
        }
    }

    const nextStatus = inspection.reviewQueueStatus || 'Pending Review';
    if (String(scan.inspectionId || '') !== String(inspection._id) || scan.inspectorReviewStatus !== nextStatus) {
        scan.inspectionId = inspection._id;
        scan.inspectorReviewStatus = nextStatus;
        if (typeof scan.save === 'function') {
            await scan.save();
        }
    }

    return inspection;
};

const serializeCustomerScansWithReviews = async (scanDocs = []) => {
    const list = Array.isArray(scanDocs) ? scanDocs : [scanDocs];
    if (list.length === 0) return [];

    const plainScans = list.map((doc) => (typeof doc?.toObject === 'function' ? doc.toObject() : { ...doc }));
    const scanIds = plainScans.map((s) => s._id).filter(Boolean);

    const inspections = (scanIds.length > 0 && canQueryModel(Inspection))
        ? await Inspection.find({ reviewType: 'scan_review', scanId: { $in: scanIds } })
        : [];
    const inspectionByScanId = new Map();
    const linkedLabIds = [];
    for (const insp of inspections) {
        inspectionByScanId.set(String(insp.scanId), insp);
        if (insp.linkedLabResultId) {
            linkedLabIds.push(insp.linkedLabResultId);
        }
    }

    const labQueryConditions = [];
    if (scanIds.length > 0) labQueryConditions.push({ analysisId: { $in: scanIds } });
    if (linkedLabIds.length > 0) labQueryConditions.push({ _id: { $in: linkedLabIds } });

    const labResults = (labQueryConditions.length > 0 && canQueryModel(LabResult))
        ? await LabResult.find(labQueryConditions.length === 1 ? labQueryConditions[0] : { $or: labQueryConditions })
        : [];

    const labById = new Map();
    const labByScanId = new Map();
    for (const lab of labResults) {
        if (lab._id) labById.set(String(lab._id), lab);
        if (lab.analysisId) labByScanId.set(String(lab.analysisId), lab);
    }

    return plainScans.map((scanObj) => {
        const insp = inspectionByScanId.get(String(scanObj._id)) || null;
        const linkedLab =
            (insp && insp.linkedLabResultId && labById.get(String(insp.linkedLabResultId))) ||
            labByScanId.get(String(scanObj._id)) ||
            null;
        const inspectorReview = buildCustomerInspectorReview(insp, linkedLab);
        scanObj.inspectorReview = inspectorReview;
        scanObj.inspectorReviewStatus = inspectorReview.status;
        if (insp && !scanObj.inspectionId) {
            scanObj.inspectionId = insp._id;
        }
        return scanObj;
    });
};

const serializeCustomerScanWithReview = async (scanDoc) => {
    if (!scanDoc) return null;
    const [serialized] = await serializeCustomerScansWithReviews([scanDoc]);
    return serialized;
};

module.exports = {
    resolveScanDishName,
    extractAiReviewReasons,
    formatCustomerBacteriaResult,
    buildCustomerInspectorReview,
    ensureScanReviewInspection,
    serializeCustomerScanWithReview,
    serializeCustomerScansWithReviews,
};
