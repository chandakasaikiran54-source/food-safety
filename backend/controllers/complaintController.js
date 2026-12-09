const Complaint = require('../models/Complaint');
const Scan = require('../models/Scan');
const { ensureScanReviewInspection } = require('../utils/scanReviewHelper');

// @desc    Submit a food safety complaint (linked to original Scan or Restaurant)
// @route   POST /api/complaints
// @access  Private
exports.submitComplaint = async (req, res, next) => {
    try {
        const { restaurantId, scanId, issueCategory, description } = req.body || {};

        const cleanCategory = typeof issueCategory === 'string' ? issueCategory.trim() : '';
        const cleanDescription = typeof description === 'string' ? description.trim() : '';

        if ((!restaurantId && !scanId) || !cleanCategory || !cleanDescription) {
            return res.status(400).json({
                success: false,
                message: 'Please provide an issue category, description, and the scan or restaurant reference.'
            });
        }

        let targetScan = null;
        if (scanId) {
            targetScan = await Scan.findById(scanId);
            if (!targetScan) {
                return res.status(404).json({
                    success: false,
                    message: 'Referenced scan was not found.'
                });
            }
            if (String(targetScan.userId) !== String(req.user._id)) {
                return res.status(403).json({
                    success: false,
                    message: 'You can only report concerns on your own food scans.'
                });
            }
            if (targetScan.isFood === false) {
                return res.status(400).json({
                    success: false,
                    message: 'Cannot submit a food safety complaint for a rejected non-food upload.'
                });
            }
        }

        const year = new Date().getFullYear();
        const suffix = `${Math.floor(1000 + Math.random() * 9000)}-${Date.now().toString().slice(-4)}`;
        const complaintId = `CMP-${year}-${suffix}`;

        const complaint = await Complaint.create({
            complaintId,
            restaurantId: restaurantId || null,
            scanId: targetScan ? targetScan._id : null,
            userId: req.user._id,
            issueCategory: cleanCategory,
            description: cleanDescription,
        });

        let inspection = null;
        if (targetScan) {
            const flaggedForOnSite = /foreign|insect|hair|stone|plastic|illness|poison|contaminat|spoil/i.test(
                `${cleanCategory} ${cleanDescription}`
            );
            inspection = await ensureScanReviewInspection({
                scan: targetScan,
                reasons: [`Customer complaint: ${cleanCategory}`],
                complaintId: complaint._id,
                flaggedForOnSite,
            });
            complaint.inspectionId = inspection._id;
            await complaint.save();
        }

        res.status(201).json({
            success: true,
            data: complaint,
            inspectionId: inspection ? inspection._id : null,
            inspectorReviewStatus: inspection ? inspection.reviewQueueStatus : null,
            complaintCount: inspection ? inspection.complaintCount : null,
            message: 'Complaint submitted and linked for inspector review.'
        });
    } catch (error) {
        console.error(error);
        next(error);
    }
};
