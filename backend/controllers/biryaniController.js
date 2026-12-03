const axios = require('axios');
const path = require('path');
const fs = require('fs');
const FormData = require('form-data');

/**
 * Controller for Biryani vs Other Food TFLite classification.
 * Proxies uploaded image to the Python TFLite inference service.
 */
exports.classifyBiryani = async (req, res) => {
    const cleanupUploadedFile = () => {
        if (req.file && req.file.path) {
            fs.unlink(req.file.path, () => {});
        }
    };

    try {
        if (!req.file) {
            return res.status(400).json({
                success: false,
                message: 'Please upload a valid JPG, PNG, or WEBP food image.'
            });
        }

        if (req.file.size === 0 || (req.file.buffer && req.file.buffer.length === 0)) {
            cleanupUploadedFile();
            return res.status(400).json({
                success: false,
                message: 'Selected file is empty. Please upload a valid JPG, PNG, or WEBP food photo.'
            });
        }

        const aiServiceBase = (process.env.AI_SERVICE_URL || 'http://127.0.0.1:8000')
            .replace(/\/analyze$/, '')
            .replace(/\/+$/, '');

        const targetUrl = `${aiServiceBase}/api/biryani/predict`;
        console.log(`[Biryani Controller] Calling AI classification service at: ${targetUrl}`);

        const formData = new FormData();
        if (req.file.buffer) {
            formData.append('image', req.file.buffer, {
                filename: req.file.originalname || 'upload.jpg',
                contentType: req.file.mimetype || 'image/jpeg',
            });
        } else {
            const absolutePath = path.resolve(req.file.path);
            formData.append('image', fs.createReadStream(absolutePath), req.file.originalname);
        }
        formData.append('filename', req.file.originalname || 'upload.jpg');

        const isLoopbackAi = /^https?:\/\/(127\.0\.0\.1|localhost)(:|\/|$)/i.test(aiServiceBase);
        try {
            const response = await axios.post(targetUrl, formData, {
                headers: formData.getHeaders(),
                timeout: 30000,
                ...(isLoopbackAi ? { proxy: false } : {}),
            });

            cleanupUploadedFile();
            return res.status(200).json({
                success: true,
                ...response.data
            });
        } catch (error) {
            cleanupUploadedFile();
            if (error.response) {
                console.error(`[Biryani Controller] AI Service returned error: ${error.response.status}`, error.response.data);
                return res.status(error.response.status).json({
                    success: false,
                    ...error.response.data
                });
            }
            console.error('[Biryani Controller] AI Service unreachable:', error.message);
            return res.status(503).json({
                success: false,
                status: 'SERVICE_UNAVAILABLE',
                message: 'Biryani classification AI service is currently unavailable.'
            });
        }
    } catch (err) {
        cleanupUploadedFile();
        console.error('[Biryani Controller] Internal Error:', err);
        return res.status(500).json({
            success: false,
            message: 'Internal server error while processing Biryani classification.'
        });
    }
};
