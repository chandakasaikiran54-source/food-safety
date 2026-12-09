const express = require('express');
const router = express.Router();
const { verifyOfficer, getDashboardStats } = require('../controllers/officerController');
const {
    listReviewQueues,
    getReviewDetail,
    updateReview,
} = require('../controllers/inspectorController');
const { protect, requireVerifiedInspector } = require('../middleware/authMiddleware');

router.post('/verify', protect, verifyOfficer);
router.get('/dashboard-stats', protect, requireVerifiedInspector, getDashboardStats);
router.get('/reviews', protect, requireVerifiedInspector, listReviewQueues);
router.get('/reviews/:id', protect, requireVerifiedInspector, getReviewDetail);
router.patch('/reviews/:id', protect, requireVerifiedInspector, updateReview);

module.exports = router;
