import React, { createContext, useState, useEffect } from 'react';
import api from '../utils/api';

export const AuthContext = createContext();

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const checkLoggedIn = async () => {
      const token = localStorage.getItem('token');
      if (token) {
        try {
          const res = await api.get('/auth/profile');
          if (res.data.success) {
            setUser(res.data.data);
          }
        } catch (error) {
          const status = error.response?.status;
          if (status === 401 || status === 403 || status === 404) {
            localStorage.removeItem('token');
          }
          console.error('Session verification failed:', status || error.message);
        }
      }
      setLoading(false);
    };
    checkLoggedIn();
  }, []);

  const login = async (email, password) => {
    const res = await api.post('/auth/login', { email, password });
    if (res.data?.success && res.data?.data?.token) {
      localStorage.setItem('token', res.data.data.token);
      setUser(res.data.data);
      return res.data.data;
    }
    const err = new Error(res.data?.message || 'Login failed');
    err.response = { status: res.status, data: res.data };
    throw err;
  };

  const register = async (name, email, password) => {
    const res = await api.post('/auth/register', { name, email, password });
    if (res.data?.success) {
      if (res.data?.data?.token) {
        localStorage.setItem('token', res.data.data.token);
        setUser(res.data.data);
        return { authenticated: true, user: res.data.data };
      }
      return {
        authenticated: false,
        message: res.data.message || 'Account created successfully. Please log in.',
      };
    }
    const err = new Error(res.data?.message || 'Registration failed');
    err.response = { status: res.status, data: res.data };
    throw err;
  };

  const refreshProfile = async () => {
    const token = localStorage.getItem('token');
    if (!token) return null;
    const res = await api.get('/auth/profile');
    if (res.data?.success) {
      setUser(res.data.data);
      return res.data.data;
    }
    return null;
  };

  const logout = () => {
    localStorage.removeItem('token');
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, login, register, refreshProfile, logout, loading }}>
      {children}
    </AuthContext.Provider>
  );
};
