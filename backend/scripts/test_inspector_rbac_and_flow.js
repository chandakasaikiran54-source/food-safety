const assert = require('assert');
const http = require('http');
const express = require('express');
const jwt = require('jsonwebtoken');
const mongoose = require('mongoose');

process.env.JWT_SECRET = process.env.JWT_SECRET || 'unit_inspector_secret_key';

const User = require('../models/User');
const VerifiedOfficer = require('../models/VerifiedOfficer');
const Scan = require('../models/Scan');
const Inspection = require('../models/Inspection');
const Complaint = require('../models/Complaint');
const LabResult = require('../models/LabResult');

const authRoutes = require('../routes/authRoutes');
const scanRoutes = require('../routes/scanRoutes');
const officerRoutes = require('../routes/officerRoutes');
const complaintRoutes = require('../routes/complaintRoutes');
const restaurantRoutes = require('../routes/restaurantRoutes');

const { extractAiReviewReasons, ensureScanReviewInspection } = require('../utils/scanReviewHelper');

const requestJson = (baseUrl, method, urlPath, { token = null, body = null } = {}) =>
    new Promise((resolve, reject) => {
        const parsed = new URL(urlPath, baseUrl);
        const payload = body !== null ? JSON.stringify(body) : null;
        const req = http.request(
            parsed,
            {
                method,
                headers: {
                    'Content-Type': 'application/json',
                    ...(token ? { Authorization: `Bearer ${token}` } : {}),
                    ...(payload ? { 'Content-Length': Buffer.byteLength(payload) } : {}),
                },
            },
            (res) => {
                let raw = '';
                res.on('data', (chunk) => { raw += chunk; });
                res.on('end', () => {
                    let json = null;
                    try { json = JSON.parse(raw); } catch {}
                    resolve({ status: res.statusCode, json, raw });
                });
            }
        );
        req.on('error', reject);
        if (payload) req.write(payload);
        req.end();
    });

async function main() {
    await mongoose.connect('mongodb://127.0.0.1:27017/unit-test');
    const app = express();
    app.use(express.json());
    app.use('/api/auth', authRoutes);
    app.use('/api/scans', scanRoutes);
    app.use('/api/officers', officerRoutes);
    app.use('/api/complaints', complaintRoutes);
    app.use('/api/restaurants', restaurantRoutes);
    app.use((err, _req, res, _next) => {
        res.status(err.statusCode || 500).json({ success: false, message: err.message });
    });

    const server = await new Promise((resolve) => {
        const s = app.listen(0, '127.0.0.1', () => resolve(s));
    });
    const baseUrl = `http://127.0.0.1:${server.address().port}`;

    try {
        // Seed active verified officer & inactive officer records
        await VerifiedOfficer.create({
            officerId: 'FDA-HYD-001',
            name: 'System Admin',
            designation: 'Food Safety Inspector',
            state: 'Telangana',
            district: 'Hyderabad',
            verificationStatus: 'VERIFIED',
        });
        await VerifiedOfficer.create({
            officerId: 'FDA-INACTIVE-999',
            name: 'Inactive Officer',
            designation: 'Food Safety Inspector',
            state: 'Telangana',
            district: 'Hyderabad',
            verificationStatus: 'INACTIVE',
        });

        // 1. Public registration CANNOT self-assign inspector/officer role or officerId
        const regOfficerAttempt = await requestJson(baseUrl, 'POST', '/api/auth/register', {
            body: {
                name: 'Attacker',
                email: 'attacker@example.com',
                password: 'Password123!',
                role: 'officer',
            },
        });
        assert.strictEqual(regOfficerAttempt.status, 403, 'Public registration must reject self-assigned role=officer');

        const regOfficerIdAttempt = await requestJson(baseUrl, 'POST', '/api/auth/register', {
            body: {
                name: 'Attacker2',
                email: 'attacker2@example.com',
                password: 'Password123!',
                officerId: 'FDA-HYD-001',
            },
        });
        assert.strictEqual(regOfficerIdAttempt.status, 403, 'Public registration must reject self-supplied officerId');

        // 2. Register legitimate customer & legitimate candidate officer
        const custReg = await requestJson(baseUrl, 'POST', '/api/auth/register', {
            body: {
                name: 'Customer One',
                email: 'customer1@example.com',
                password: 'Password123!',
            },
        });
        assert.strictEqual(custReg.status, 201);
        assert.strictEqual(custReg.json.data.role, 'user');
        const custToken = custReg.json.data.token;
        const custUserId = custReg.json.data._id;

        const otherCustReg = await requestJson(baseUrl, 'POST', '/api/auth/register', {
            body: {
                name: 'Customer Two',
                email: 'customer2@example.com',
                password: 'Password123!',
            },
        });
        const otherCustToken = otherCustReg.json.data.token;

        // Unverified officer record directly in User (role=officer WITHOUT VerifiedOfficer active verification)
        const unverifiedOfficerUser = await User.create({
            name: 'Unverified Officer',
            email: 'unverified-officer@example.com',
            password: 'Password123!',
            role: 'officer',
            officerId: 'FDA-INACTIVE-999',
        });
        const unverifiedToken = jwt.sign({ id: unverifiedOfficerUser._id }, process.env.JWT_SECRET, { expiresIn: '1h' });

        // Verified officer account upgraded via /api/officers/verify
        const officerCandidateReg = await requestJson(baseUrl, 'POST', '/api/auth/register', {
            body: {
                name: 'Inspector Rao',
                email: 'inspector.rao@example.com',
                password: 'Password123!',
            },
        });
        const officerToken = officerCandidateReg.json.data.token;

        // Before verification, inspector endpoints MUST return 403
        for (const [tok, label] of [
            [custToken, 'customer'],
            [officerToken, 'unverified user'],
            [unverifiedToken, 'INACTIVE officer'],
        ]) {
            const r1 = await requestJson(baseUrl, 'GET', '/api/officers/reviews', { token: tok });
            assert.strictEqual(r1.status, 403, `${label} must get 403 on GET /api/officers/reviews`);
            const r2 = await requestJson(baseUrl, 'GET', '/api/officers/dashboard-stats', { token: tok });
            assert.strictEqual(r2.status, 403, `${label} must get 403 on GET /api/officers/dashboard-stats`);
            const r3 = await requestJson(baseUrl, 'POST', '/api/restaurants/inspect', { token: tok, body: {} });
            assert.strictEqual(r3.status, 403, `${label} must get 403 on POST /api/restaurants/inspect`);
        }

        // Upgrade via existing /api/officers/verify endpoint
        const verifyRes = await requestJson(baseUrl, 'POST', '/api/officers/verify', {
            token: officerToken,
            body: { officerId: 'FDA-HYD-001', state: 'Telangana', district: 'Hyderabad' },
        });
        assert.strictEqual(verifyRes.status, 200);
        assert.strictEqual(verifyRes.json.data.role, 'officer');
        assert.strictEqual(verifyRes.json.data.officerId, 'FDA-HYD-001');

        // 3. AI visual concern automatically enters Pending Review, plus customer ratings preserved
        const flaggedScan = await Scan.create({
            userId: custUserId,
            image: '/uploads/mock-flagged-biryani.jpg',
            isFood: true,
            detectedFood: 'Chicken Biryani',
            category: 'Biryani',
            qualityScore: 80,
            defectScore: 42,
            visualAssessmentStatus: 'POTENTIAL_VISUAL_CONCERN',
            customerAssessment: { tasteRating: 4, overallQualityRating: 2 },
            userFeedbackScore: 50,
            finalQualityScore: 71,
            qualityDisplayMode: 'COMBINED',
            riceChickenVisualCheck: {
                sectionTitle: 'Rice and chicken visual check',
                note: 'A photo cannot verify hygiene or detect bacteria.',
                rice: {
                    visible: true,
                    status: 'Visible concern',
                    observation: 'Possible dark foreign object spotted near rice center.',
                },
                chicken: {
                    visible: true,
                    status: 'No obvious visible concern in this photo',
                    observation: 'Golden-brown surface.',
                },
            },
        });
        const aiReasons = extractAiReviewReasons(flaggedScan);
        assert.strictEqual(aiReasons.shouldQueue, true);
        assert.strictEqual(aiReasons.flaggedForOnSite, true);
        await ensureScanReviewInspection({
            scan: flaggedScan,
            reasons: aiReasons.reasons,
            flaggedForOnSite: aiReasons.flaggedForOnSite,
        });

        // Clean scan WITHOUT AI concern initially ('Not requested')
        const cleanScan = await Scan.create({
            userId: custUserId,
            image: '/uploads/mock-clean-biryani.jpg',
            isFood: true,
            detectedFood: 'Chicken Biryani',
            category: 'Biryani',
            qualityScore: 80,
            customerAssessment: { tasteRating: 4, overallQualityRating: 2 },
            userFeedbackScore: 50,
            finalQualityScore: 71,
            qualityDisplayMode: 'COMBINED',
            riceChickenVisualCheck: {
                sectionTitle: 'Rice and chicken visual check',
                note: 'A photo cannot verify hygiene or detect bacteria.',
                rice: { visible: true, status: 'No obvious visible concern in this photo', observation: 'Even rice grains' },
                chicken: { visible: true, status: 'No obvious visible concern in this photo', observation: 'Even browning' },
            },
        });

        // Customer cannot access inspector review detail even for their own scan
        const custDetailAttempt = await requestJson(baseUrl, 'GET', `/api/officers/reviews/${flaggedScan.inspectionId}`, {
            token: custToken,
        });
        assert.strictEqual(custDetailAttempt.status, 403);

        // Other customer cannot file a complaint on someone else's scan
        const crossUserComplaint = await requestJson(baseUrl, 'POST', '/api/complaints', {
            token: otherCustToken,
            body: { scanId: cleanScan._id, issueCategory: 'Poor Hygiene', description: 'Unauthorized' },
        });
        assert.strictEqual(crossUserComplaint.status, 403);

        // 4. Customer submits TWO complaints on cleanScan -> creates ONE inspection record without duplication
        const cmp1 = await requestJson(baseUrl, 'POST', '/api/complaints', {
            token: custToken,
            body: {
                scanId: cleanScan._id,
                issueCategory: 'Suspected foreign object in rice',
                description: 'Hard dark speck found in lower rice layer.',
            },
        });
        assert.strictEqual(cmp1.status, 201);
        assert.strictEqual(cmp1.json.inspectorReviewStatus, 'Pending Review');
        assert.strictEqual(cmp1.json.complaintCount, 1);

        const cmp2 = await requestJson(baseUrl, 'POST', '/api/complaints', {
            token: custToken,
            body: {
                scanId: cleanScan._id,
                issueCategory: 'Excessive charring / burnt food',
                description: 'Additional charred underside piece noticed.',
            },
        });
        assert.strictEqual(cmp2.status, 201);
        assert.strictEqual(cmp2.json.complaintCount, 2);
        assert.strictEqual(String(cmp1.json.inspectionId), String(cmp2.json.inspectionId), 'Repeated complaints must reuse single Inspection');

        const inspectionsForClean = await Inspection.find({ reviewType: 'scan_review', scanId: cleanScan._id });
        assert.strictEqual(inspectionsForClean.length, 1, 'Expected exactly 1 inspection per scanId');

        // 5. Verified inspector checks dashboard queues
        const queueRes = await requestJson(baseUrl, 'GET', '/api/officers/reviews', { token: officerToken });
        assert.strictEqual(queueRes.status, 200);
        assert.strictEqual(queueRes.json.data.counts.pendingReview, 2);

        const targetReviewId = cmp1.json.inspectionId;
        const reviewDetailRes = await requestJson(baseUrl, 'GET', `/api/officers/reviews/${targetReviewId}`, {
            token: officerToken,
        });
        assert.strictEqual(reviewDetailRes.status, 200);
        assert.strictEqual(reviewDetailRes.json.data.scan.customerAssessment.tasteRating, 4);
        assert.strictEqual(reviewDetailRes.json.data.scan.customerAssessment.overallQualityRating, 2);
        assert.strictEqual(reviewDetailRes.json.data.labResult, null, 'No unlinked bacteria result may appear');

        // Move to In Review -> verify Pending=1, In Review=1
        const startRes = await requestJson(baseUrl, 'PATCH', `/api/officers/reviews/${targetReviewId}`, {
            token: officerToken,
            body: { action: 'start', inspectionMode: 'On-site inspection' },
        });
        assert.strictEqual(startRes.status, 200);
        assert.strictEqual(startRes.json.data.inspection.reviewQueueStatus, 'In Review');
        assert.strictEqual(startRes.json.data.inspection.inspectorOfficerId, 'FDA-HYD-001');

        // Complete review with On-site inspection & private internal notes (NO fake bacteria result)
        const completeRes = await requestJson(baseUrl, 'PATCH', `/api/officers/reviews/${targetReviewId}`, {
            token: officerToken,
            body: {
                action: 'complete',
                inspectionMode: 'On-site inspection',
                flaggedForOnSite: true,
                finding: 'On-site premises check found uncovered spice & rice holding tray near preparation area.',
                supportingObservation: 'Physical visit witnessed uncovered steam table container and charred pan residue.',
                followUpAction: 'Issued cleaning and covered-storage corrective directive; re-audit scheduled.',
                internalNotes: 'CONFIDENTIAL_OFFICER_NOTE_KEEP_PRIVATE',
            },
        });
        assert.strictEqual(completeRes.status, 200);
        assert.strictEqual(completeRes.json.data.inspection.reviewQueueStatus, 'Completed');
        assert.strictEqual(completeRes.json.data.inspection.inspectorOfficerId, 'FDA-HYD-001');
        assert.ok(completeRes.json.data.inspection.reviewedAt);

        // 6. Customer fetches their Scan result -> original 70/30 score & ratings preserved; internal notes hidden; bacteria null
        const customerScanRes = await requestJson(baseUrl, 'GET', `/api/scans/${cleanScan._id}`, { token: custToken });
        assert.strictEqual(customerScanRes.status, 200);
        const custScan = customerScanRes.json.data;
        assert.strictEqual(custScan.qualityScore, 80);
        assert.strictEqual(custScan.finalQualityScore, 71);
        assert.strictEqual(custScan.customerAssessment.tasteRating, 4);
        assert.strictEqual(custScan.customerAssessment.overallQualityRating, 2);
        assert.strictEqual(custScan.inspectorReview.status, 'Completed');
        assert.strictEqual(
            custScan.inspectorReview.finding,
            'On-site premises check found uncovered spice & rice holding tray near preparation area.'
        );
        assert.strictEqual(
            custScan.inspectorReview.followUpAction,
            'Issued cleaning and covered-storage corrective directive; re-audit scheduled.'
        );
        assert.strictEqual(custScan.inspectorReview.bacteriaResult, null);
        assert.strictEqual('internalNotes' in custScan.inspectorReview, false, 'internalNotes key must NOT be returned to customer');
        assert.ok(!customerScanRes.raw.includes('CONFIDENTIAL_OFFICER_NOTE_KEEP_PRIVATE'), 'Private inspector notes leaked into customer API payload!');

        // 7. When a documented LabResult IS linked to a scan, customer & inspector see ONLY that documented bacteria result
        await LabResult.create({
            sampleId: 'LAB-DOC-77',
            analysisId: cleanScan._id,
            testType: 'Standard Plate Count',
            measuredValue: '< 100 CFU/g',
            referenceLimit: '< 1000 CFU/g',
            result: 'Within acceptable documented laboratory limit',
            laboratory: 'State Food Testing Lab',
            verificationStatus: 'VERIFIED',
        });
        const customerAfterLab = await requestJson(baseUrl, 'GET', `/api/scans/${cleanScan._id}`, { token: custToken });
        assert.strictEqual(
            customerAfterLab.json.data.inspectorReview.bacteriaResult.testType,
            'Standard Plate Count'
        );
        assert.strictEqual(
            customerAfterLab.json.data.inspectorReview.bacteriaResult.result,
            'Within acceptable documented laboratory limit'
        );

        console.log('ALL INSPECTOR RBAC, QUEUE, EVIDENCE ISOLATION & CUSTOMER VIEW CHECKS PASSED!');
    } finally {
        server.close();
    }
}

main().catch((err) => {
    console.error('TEST FAILED:', err);
    process.exit(1);
});
